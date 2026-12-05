//! Scratch for reading tiled textures before detiling. Sharing it between
//! reads on a worker saves allocations, but one large texture can leave the
//! worker holding a large buffer for the rest of the run.

#[cfg(windows)]
thread_local! {
    static READ: std::cell::RefCell<Vec<u8>> = const { std::cell::RefCell::new(Vec::new()) };
}

/// Calls `f` with the full scratch span. The caller fills the bytes it reads.
/// A read larger than the configured cache limit uses a temporary buffer.
#[cfg(windows)]
pub(crate) fn with_read<R>(size: usize, f: impl FnOnce(&mut [u8]) -> R) -> R {
    static LIMIT: std::sync::OnceLock<usize> = std::sync::OnceLock::new();
    let limit = *LIMIT.get_or_init(|| {
        limit_bytes(std::env::var("DARNER_TEXTURE_READ_CACHE_MB").ok().as_deref())
    });
    READ.with(|read| with_buffer(&mut read.borrow_mut(), limit, size, f))
}

fn limit_bytes(value: Option<&str>) -> usize {
    const MIB: usize = 1 << 20;
    value
        .and_then(|v| v.trim().parse::<usize>().ok())
        .filter(|&mb| mb != 0)
        .and_then(|mb| mb.checked_mul(MIB))
        .unwrap_or(usize::MAX)
}

fn with_buffer<R>(read: &mut Vec<u8>, limit: usize, size: usize, f: impl FnOnce(&mut [u8]) -> R) -> R {
    if size > limit {
        return f(&mut vec![0; size]);
    }
    if size > read.len() {
        // Vec's usual geometric growth can overshoot the cap even when the
        // requested read fits. Keep geometric growth within the cap.
        if size > read.capacity() && limit != usize::MAX {
            let capacity = read.capacity().saturating_mul(2).max(size).min(limit);
            read.reserve_exact(capacity - read.len());
        }
        read.resize(size, 0);
    }
    f(&mut read[..size])
}

#[cfg(test)]
mod tests {
    use super::{limit_bytes, with_buffer};

    #[test]
    fn zero_and_unset_keep_the_existing_cache_policy() {
        for value in [None, Some("0"), Some(""), Some("bad"), Some("18446744073709551615")] {
            assert_eq!(limit_bytes(value), usize::MAX);
        }
        assert_eq!(limit_bytes(Some(" 8 ")), 8 << 20);
    }

    #[test]
    fn small_reads_reuse_storage_and_growth_stays_within_the_limit() {
        let mut read = Vec::new();
        with_buffer(&mut read, 12, 7, |bytes| bytes.fill(7));
        with_buffer(&mut read, 12, 9, |bytes| {
            assert_eq!(bytes, &[7, 7, 7, 7, 7, 7, 7, 0, 0]);
        });
        assert!(read.capacity() <= 12);
        let pointer = read.as_ptr();
        with_buffer(&mut read, 12, 4, |bytes| assert_eq!(bytes, &[7; 4]));
        assert_eq!(read.as_ptr(), pointer);
    }

    #[test]
    fn large_reads_get_every_byte_without_growing_the_cache() {
        let mut read = vec![1; 8];
        let capacity = read.capacity();
        let result = with_buffer(&mut read, 8, 64, |bytes| {
            assert_eq!(bytes.len(), 64);
            bytes.copy_from_slice(&std::array::from_fn::<_, 64, _>(|i| i as u8));
            u64::from(bytes[0]) + u64::from(bytes[63])
        });
        assert_eq!(result, 63);
        assert_eq!(read.capacity(), capacity);
        assert_eq!(read, vec![1; 8]);
    }
}
