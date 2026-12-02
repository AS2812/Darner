//! `DARNER_NATIVE_UI_OUTPUT=1`: without a frame-generation swap chain, compose
//! sampleable title planes into the window's client pixels and draw Darner's
//! overlays there. The title's interface plane is still resampled.
//! Fit the title's composition inside the output without changing its aspect.

use std::time::{Duration, Instant};
use windows::Win32::Foundation::{HWND, RECT};
use windows::Win32::UI::WindowsAndMessaging::{GetClientRect, IsIconic};

pub(super) fn enabled() -> bool {
    crate::asked_for!("DARNER_NATIVE_UI_OUTPUT")
}

#[derive(Default)]
pub(super) struct Output {
    candidate: Option<((u32, u32), Instant)>,
    refused: Option<(u32, u32)>,
}

impl Output {
    pub(super) fn size(&mut self, hwnd: HWND, title: (u32, u32), current: (u32, u32)) -> (u32, u32) {
        let mut area = RECT::default();
        // SAFETY: the HWND is the presenter's window.
        if unsafe { IsIconic(hwnd).as_bool() || GetClientRect(hwnd, &mut area).is_err() } {
            return current;
        }
        let client = ((area.right - area.left).max(0) as u32, (area.bottom - area.top).max(0) as u32);
        self.select(client, title, current, Instant::now())
    }

    fn select(&mut self, client: (u32, u32), title: (u32, u32), current: (u32, u32), now: Instant) -> (u32, u32) {
        if client.0 == 0 || client.1 == 0 {
            return current;
        }
        let (cw, ch) = client;
        // Bound memory as well as each dimension, and require the fitted title
        // to occupy at least half the output. This accepts even 32:9 for a
        // 16:9 title, but not a mostly black portrait or extreme-wide buffer.
        let (wide, tall) = (u64::from(cw) * u64::from(title.1), u64::from(ch) * u64::from(title.0));
        let desired = if title.0 != 0 && title.1 != 0
            && cw >= title.0 && ch >= title.1 && cw <= 4096 && ch <= 4096
            && u64::from(cw) * u64::from(ch) <= 4096 * 2160
            && wide.max(tall) <= 2 * wide.min(tall)
        {
            client
        } else {
            title
        };
        if Some(desired) == self.refused {
            return title;
        }
        // Wait for the client to stop changing rather than draining the
        // present queue on every frame while the window is being dragged.
        if let Some((last, since)) = self.candidate
            && last == desired
        {
            if now.duration_since(since) >= Duration::from_millis(200) {
                self.refused = None;
                return desired;
            }
        } else {
            self.candidate = Some((desired, now));
        }
        current
    }

    pub(super) fn refuse(&mut self, size: (u32, u32)) {
        self.refused = Some(size);
    }
}

/// Left, top, width and height of the title frame, in output pixels.
pub(super) fn content_rect((tw, th): (u32, u32), (w, h): (u32, u32)) -> [u32; 4] {
    if tw == 0 || th == 0 || w == 0 || h == 0 {
        return [0, 0, w, h];
    }
    let wide = u64::from(w) * u64::from(th);
    let tall = u64::from(h) * u64::from(tw);
    let (cw, ch) = if wide > tall {
        ((tall / u64::from(th)).max(1) as u32, h)
    } else {
        (w, (wide / u64::from(tw)).max(1) as u32)
    };
    [(w - cw) / 2, (h - ch) / 2, cw, ch]
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn ultrawide_output_preserves_title_aspect() {
        assert_eq!(content_rect((1920, 1080), (2560, 1440)), [0, 0, 2560, 1440]);
        assert_eq!(content_rect((1920, 1080), (3440, 1440)), [440, 0, 2560, 1440]);
        assert_eq!(content_rect((1920, 1080), (1920, 1200)), [0, 60, 1920, 1080]);
        assert_eq!(content_rect((0, 0), (1920, 1080)), [0, 0, 1920, 1080]);
    }

    #[test]
    fn waits_for_stable_size_and_recovers_after_a_refusal() {
        let mut output = Output::default();
        let now = Instant::now();
        let title = (1920, 1080);
        let client = (3440, 1440);
        assert_eq!(output.select(client, title, title, now), title);
        let later = now + Duration::from_millis(250);
        assert_eq!(output.select(client, title, title, later), client);
        output.refuse(client);
        assert_eq!(output.select(client, title, title, later), title);
        let other = (2560, 1440);
        assert_eq!(output.select(other, title, title, later), title);
        assert_eq!(output.select(other, title, title, later + Duration::from_millis(250)), other);
    }

    #[test]
    fn invalid_or_small_clients_keep_or_return_to_title_size() {
        let mut output = Output::default();
        let now = Instant::now();
        let title = (1920, 1080);
        let current = (2560, 1440);
        assert_eq!(output.select((0, 0), title, current, now), current);
        assert_eq!(output.select((1280, 720), title, current, now), current);
        assert_eq!(output.select((1280, 720), title, current, now + Duration::from_millis(200)), title);
        assert_eq!(output.select((7680, 4320), title, title, now), title);
    }

    #[test]
    fn rejects_mostly_empty_or_excessively_large_outputs() {
        let title = (1920, 1080);
        let now = Instant::now();
        for client in [(2160, 3840), (4096, 4096), (4096, 1080)] {
            let mut output = Output::default();
            assert_eq!(output.select(client, title, title, now + Duration::from_secs(1)), title);
            assert_eq!(output.select(client, title, title, now + Duration::from_secs(2)), title);
        }
        for client in [(3440, 1440), (3840, 1080), (3840, 2160)] {
            let mut output = Output::default();
            assert_eq!(output.select(client, title, title, now), title);
            assert_eq!(output.select(client, title, title, now + Duration::from_millis(200)), client);
        }
    }
}
