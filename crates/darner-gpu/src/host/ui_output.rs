//! `DARNER_NATIVE_UI_OUTPUT=1`: without a frame-generation swap chain, compose
//! sampleable title planes into the window's client pixels and draw Darner's
//! overlays there. The title's interface plane is still resampled.
//! Keep the existing output on displays of a different aspect rather than
//! stretch the title's composition or change its safe area.

use windows::Win32::Foundation::{HWND, RECT};
use windows::Win32::UI::WindowsAndMessaging::{GetClientRect, IsIconic};

pub(super) fn enabled() -> bool {
    crate::asked_for!("DARNER_NATIVE_UI_OUTPUT")
}

pub(super) fn size(hwnd: HWND, title: (u32, u32), current: (u32, u32)) -> (u32, u32) {
    let mut area = RECT::default();
    // SAFETY: the HWND is the presenter's window; a failed query leaves the title size usable.
    let client = unsafe {
        if IsIconic(hwnd).as_bool() {
            return select_size(current, title);
        }
        GetClientRect(hwnd, &mut area).is_ok()
    };
    if !client {
        return title;
    }
    select_size(
        ((area.right - area.left).max(0) as u32, (area.bottom - area.top).max(0) as u32),
        title,
    )
}

fn select_size(client: (u32, u32), title: (u32, u32)) -> (u32, u32) {
    // Allow a pixel of rounding from the title window's aspect-preserving fit.
    let (cw, ch) = (u64::from(client.0), u64::from(client.1));
    let (tw, th) = (u64::from(title.0), u64::from(title.1));
    if tw > 0 && th > 0 && cw >= tw && ch >= th && cw <= 4096 && ch <= 4096
        && (cw * th).abs_diff(ch * tw) <= tw.max(th)
    {
        client
    } else {
        title
    }
}

#[cfg(test)]
mod tests {
    use super::select_size;

    #[test]
    fn upscales_only_to_an_aspect_matching_supported_client() {
        let title = (1920, 1080);
        assert_eq!(select_size((2560, 1440), title), (2560, 1440));
        assert_eq!(select_size((2559, 1440), title), (2559, 1440));
        assert_eq!(select_size((3440, 1440), title), title);
        assert_eq!(select_size((1280, 720), title), title);
        assert_eq!(select_size((0, 0), title), title);
        assert_eq!(select_size((7680, 4320), title), title);
    }
}
