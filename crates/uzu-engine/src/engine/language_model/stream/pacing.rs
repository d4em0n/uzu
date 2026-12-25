//! Opt-in, request-local inference pacing. This is not a hardware wattage cap.
//! Count accepted tokens, not speculative proposals or SSE chunks.
use std::{
    sync::OnceLock,
    time::{Duration, Instant},
};

#[derive(Clone, Copy, Debug, Default)]
pub(super) struct Pacing {
    decode_tps: Option<u32>,
    duty_percent: Option<u32>,
}

static SERVER_PACING: OnceLock<Pacing> = OnceLock::new();

/// Configure pacing once, before starting the CLI server. None means unlimited.
/// This is process-wide configuration, but timing is local to each inference batch.
pub fn configure_server_pacing(
    max_decode_tps: Option<u32>,
    max_gpu_duty_cycle: Option<u32>,
) -> Result<(), &'static str> {
    if max_decode_tps.is_some_and(|rate| !(1..=10_000).contains(&rate)) {
        return Err("max-decode-tps must be between 1 and 10000");
    }
    if max_gpu_duty_cycle.is_some_and(|duty| !(1..=100).contains(&duty)) {
        return Err("max-gpu-duty-cycle must be between 1 and 100");
    }
    SERVER_PACING
        .set(Pacing {
            decode_tps: max_decode_tps,
            duty_percent: max_gpu_duty_cycle.filter(|duty| *duty < 100),
        })
        .map_err(|_| "server pacing has already been configured")
}

impl Pacing {
    pub(super) fn server() -> Self {
        SERVER_PACING.get().copied().unwrap_or_default()
    }

    pub(super) fn active(self) -> bool {
        self.decode_tps.is_some() || self.duty_percent.is_some()
    }

    pub(super) fn prefill_start(self) -> Option<Instant> {
        self.duty_percent.map(|_| Instant::now())
    }

    pub(super) fn decode_start(self) -> Option<Instant> {
        self.active().then(Instant::now)
    }

    // Charge the entire active batch (including CPU/NVMe overhead) against
    // the budget, so this is a conservative GPU duty-cycle approximation.
    // Never accumulate credit during idle periods or slow batches.
    pub(super) fn delay(self, elapsed: Duration, accepted: Option<usize>) -> Duration {
        let mut target = elapsed;
        if let Some(duty) = self.duty_percent {
            target = target.max(elapsed.mul_f64(100.0 / f64::from(duty)));
        }
        if let (Some(tokens), Some(rate)) = (accepted, self.decode_tps) {
            target = target.max(Duration::from_secs_f64(tokens as f64 / f64::from(rate)));
        }
        target.saturating_sub(elapsed)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn ms(n: u64) -> Duration {
        Duration::from_millis(n)
    }

    #[test]
    fn unlimited_never_waits() {
        assert_eq!(Pacing::default().delay(ms(20), Some(10)), Duration::ZERO);
    }

    #[test]
    fn accepted_tokens_set_rate() {
        let pacing = Pacing { decode_tps: Some(60), duty_percent: None };
        assert_eq!(pacing.delay(ms(30), Some(6)), ms(70));
        assert_eq!(pacing.delay(ms(120), Some(6)), Duration::ZERO);
        assert_eq!(pacing.delay(ms(30), None), Duration::ZERO);
    }

    #[test]
    fn duty_cycle_applies_to_prefill_and_decode() {
        let pacing = Pacing { decode_tps: Some(60), duty_percent: Some(25) };
        assert_eq!(pacing.delay(ms(50), None), ms(150));
        assert_eq!(pacing.delay(ms(50), Some(6)), ms(150));
        assert_eq!(pacing.delay(ms(10), Some(6)), ms(90));
    }
}
