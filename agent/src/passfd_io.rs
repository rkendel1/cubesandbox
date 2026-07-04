// SPDX-License-Identifier: Apache-2.0
//

use lazy_static::lazy_static;
use slog::{info, warn, Logger};
use std::collections::HashMap;
use std::sync::Arc;
use std::time::Duration;
use tokio::sync::Mutex;
use tokio_vsock::{VsockAddr, VsockListener, VsockStream};

const PASSFD_STREAM_TIMEOUT: Duration = Duration::from_secs(5);

struct PassfdState {
    streams: HashMap<u32, VsockStream>,
    waiters: HashMap<u32, tokio::sync::oneshot::Sender<()>>,
}

impl PassfdState {
    fn new() -> Self {
        Self {
            streams: HashMap::new(),
            waiters: HashMap::new(),
        }
    }
}

lazy_static! {
    static ref PASSFD_STATE: Arc<Mutex<PassfdState>> = Arc::new(Mutex::new(PassfdState::new()));
}

pub async fn start_passfd_listener(logger: Logger) -> anyhow::Result<()> {
    let addr = VsockAddr::new(libc::VMADDR_CID_ANY, protocols::PASSFD_LISTENER_PORT);
    let listener = VsockListener::bind(addr)?;

    info!(
        logger,
        "Listening for passfd connections on port {}",
        protocols::PASSFD_LISTENER_PORT
    );

    tokio::spawn(async move {
        loop {
            match listener.accept().await {
                Ok((stream, addr)) => {
                    let port = addr.port();
                    let waiter = {
                        let mut state = PASSFD_STATE.lock().await;
                        state.streams.insert(port, stream);
                        state.waiters.remove(&port)
                    };
                    if let Some(tx) = waiter {
                        let _ = tx.send(());
                    }

                    info!(logger, "Accepted passfd connection on port {}", port);
                }
                Err(e) => {
                    warn!(logger, "Error accepting passfd connection: {:?}", e);
                }
            }
        }
    });

    Ok(())
}

pub async fn take_stream(port: u32) -> anyhow::Result<VsockStream> {
    let timeout_future = tokio::time::sleep(PASSFD_STREAM_TIMEOUT);
    tokio::pin!(timeout_future);

    let rx = {
        let mut state = PASSFD_STATE.lock().await;
        if let Some(stream) = state.streams.remove(&port) {
            return Ok(stream);
        }

        let (tx, rx) = tokio::sync::oneshot::channel();
        state.waiters.insert(port, tx);
        rx
    };

    tokio::select! {
        res = rx => {
            if res.is_ok() {
                let mut state = PASSFD_STATE.lock().await;
                if let Some(stream) = state.streams.remove(&port) {
                    return Ok(stream);
                }
            }
            Err(anyhow::anyhow!("Stream not found for port {} after notify", port))
        }
        _ = &mut timeout_future => {
            let mut state = PASSFD_STATE.lock().await;
            state.waiters.remove(&port);
            Err(anyhow::anyhow!("Timeout waiting for passfd stream on port {}", port))
        }
    }
}

pub fn has_passfd_ports(stdin_port: u32, stdout_port: u32, stderr_port: u32) -> bool {
    stdin_port > 0 || stdout_port > 0 || stderr_port > 0
}

async fn take_optional_stream(port: u32) -> anyhow::Result<Option<VsockStream>> {
    if port > 0 {
        take_stream(port).await.map(Some)
    } else {
        Ok(None)
    }
}

/// Helper function to create ProcessIo by connecting to the passed vsock ports
pub async fn create_process_io(
    stdin_port: u32,
    stdout_port: u32,
    stderr_port: u32,
) -> anyhow::Result<rustjail::process::ProcessIo> {
    let (stdin, stdout, stderr) = tokio::try_join!(
        take_optional_stream(stdin_port),
        take_optional_stream(stdout_port),
        take_optional_stream(stderr_port),
    )?;

    Ok(rustjail::process::ProcessIo::new(stdin, stdout, stderr))
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::time::Duration;

    #[tokio::test]
    async fn test_take_stream_timeout() {
        let port = 9999;

        let start = std::time::Instant::now();
        let result = take_stream(port).await;
        let elapsed = start.elapsed();

        assert!(result.is_err());
        assert_eq!(
            result.err().unwrap().to_string(),
            format!("Timeout waiting for passfd stream on port {}", port)
        );

        // Timeout is 5 seconds, should be roughly around 5s
        assert!(elapsed >= Duration::from_secs(5));

        // Ensure waiter is removed after timeout
        let state = PASSFD_STATE.lock().await;
        assert!(!state.waiters.contains_key(&port));
    }
}
