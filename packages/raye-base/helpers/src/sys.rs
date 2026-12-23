// SPDX-License-Identifier: GPL-3.0-or-later
//! The few system calls the standard library does not offer.
use std::collections::{BTreeMap, BTreeSet};
use std::ffi::{CString, OsStr, OsString};
use std::fs::File;
use std::io::{ErrorKind, Read};
use std::os::fd::{AsRawFd, FromRawFd};
use std::os::raw::{c_char, c_int, c_ulong};
use std::os::unix::ffi::OsStrExt;
use std::path::{Path, PathBuf};
use std::time::{Duration, Instant};

#[repr(C)]
struct PollFd {
    fd: c_int,
    events: i16,
    revents: i16,
}

#[repr(C)]
struct NetlinkAddress {
    family: u16,
    pad: u16,
    pid: u32,
    groups: u32,
}

extern "C" {
    fn getuid() -> u32;
    fn statvfs(path: *const c_char, buffer: *mut [u64; 16]) -> c_int;
    fn setxattr(path: *const c_char, name: *const c_char, value: *const u8, size: usize, flags: c_int) -> c_int;
    fn removexattr(path: *const c_char, name: *const c_char) -> c_int;
    fn poll(fds: *mut PollFd, count: c_ulong, timeout_ms: c_int) -> c_int;
    fn inotify_init1(flags: c_int) -> c_int;
    fn socket(domain: c_int, kind: c_int, protocol: c_int) -> c_int;
    fn bind(fd: c_int, address: *const NetlinkAddress, length: u32) -> c_int;
    fn inotify_add_watch(fd: c_int, path: *const c_char, mask: u32) -> c_int;
    fn inotify_rm_watch(fd: c_int, watch: c_int) -> c_int;
}

const AF_NETLINK: c_int = 16;
const SOCK_DGRAM: c_int = 2;
const NETLINK_KOBJECT_UEVENT: c_int = 15;
/// The kernel's own events, not the ones udev sends again.
const KERNEL_EVENTS: u32 = 1;
const POLLIN: i16 = 0x1;
const POLLPRI: i16 = 0x2;
const O_NONBLOCK: c_int = 0o4000;
const O_CLOEXEC: c_int = 0o2_000_000;
const IN_CLOSE_WRITE: u32 = 0x8;
const IN_MOVED_TO: u32 = 0x80;
const IN_CREATE: u32 = 0x100;
const IN_Q_OVERFLOW: u32 = 0x4000;
const IN_IGNORED: u32 = 0x8000;
const IN_ONLYDIR: u32 = 0x0100_0000;

pub fn uid() -> u32 {
    // SAFETY: getuid takes nothing and cannot fail.
    unsafe { getuid() }
}

/// Free bytes (for a person, not root) and size of the file system of `path`.
pub fn disk_space(path: &Path) -> Option<(u64, u64)> {
    // struct statvfs on x86-64 is 112 bytes: f_bsize, f_frsize, f_blocks,
    // f_bfree and f_bavail come first, 8 bytes each
    const { assert!(cfg!(all(target_arch = "x86_64", target_env = "gnu"))) };
    let path = CString::new(path.as_os_str().as_bytes()).ok()?;
    let mut buffer = [0u64; 16];
    // SAFETY: a string that ends in NUL, and room for the whole struct.
    let done = unsafe { statvfs(path.as_ptr(), &mut buffer) } == 0;
    let [_, unit, blocks, _, available, ..] = buffer;
    done.then(|| (available.saturating_mul(unit), blocks.saturating_mul(unit)))
}

/// Writes a mark (an extended attribute) on a file or folder; None removes
/// it, and one that is not there is as good as removed.
pub fn set_mark(path: &Path, name: &str, value: Option<&str>) -> std::io::Result<()> {
    const ENODATA: i32 = 61;
    let path = CString::new(path.as_os_str().as_bytes())?;
    let name = CString::new(name)?;
    // SAFETY: strings that end in NUL, and a value given with its length.
    let done = unsafe {
        match value {
            Some(value) => setxattr(path.as_ptr(), name.as_ptr(), value.as_ptr(), value.len(), 0),
            None => removexattr(path.as_ptr(), name.as_ptr()),
        }
    };
    let error = std::io::Error::last_os_error();
    if done == 0 || (value.is_none() && error.raw_os_error() == Some(ENODATA)) {
        return Ok(());
    }
    Err(error)
}

/// What to wait for in the file system.
#[derive(Clone)]
pub enum Target {
    /// This file is written or replaced.
    File(PathBuf),
    /// Anything appears in this folder.
    Inside(PathBuf),
}

/// The names that count in a watched folder; None: all of them.
type Names = Option<BTreeSet<OsString>>;

/// The folders to watch for `targets`. For a path whose folder does not
/// exist yet, the closest one that does, and there only the next name on the
/// way: the rest of a home folder is nobody's business here.
fn folders(targets: &[Target]) -> Option<BTreeMap<PathBuf, Names>> {
    let mut found: BTreeMap<PathBuf, Names> = BTreeMap::new();
    for target in targets {
        let path = match target {
            Target::Inside(folder) if folder.is_dir() => {
                found.insert(folder.clone(), None);
                continue;
            }
            Target::Inside(path) | Target::File(path) => path,
        };
        let folder = path.ancestors().skip(1).find(|a| a.is_dir())?;
        let name = path.strip_prefix(folder).ok()?.iter().next()?;
        if let Some(names) = found.entry(folder.to_owned()).or_insert_with(|| Some(BTreeSet::new())) {
            names.insert(name.to_owned());
        }
    }
    Some(found)
}

/// Sleeps until something that matters happens. Uses no processor time
/// while nothing does.
pub struct Waiter {
    inotify: Option<File>,
    targets: Vec<Target>,
    watched: BTreeMap<c_int, Names>,
    mounts: Option<File>,
    power: Option<File>,
}

impl Waiter {
    pub fn new(targets: Vec<Target>) -> Self {
        // SAFETY: a new descriptor, owned by the File made from it only.
        let inotify = unsafe {
            let fd = inotify_init1(O_NONBLOCK | O_CLOEXEC);
            (fd >= 0).then(|| File::from_raw_fd(fd))
        };
        Waiter { inotify, targets, watched: BTreeMap::new(), mounts: None, power: None }
    }

    /// Also a file system that is mounted or unmounted (/proc/mounts).
    pub fn with_mounts(mut self, mounts: &Path) -> Self {
        self.mounts = File::open(mounts).ok();
        self
    }

    /// Also the kernel's events about chargers and batteries.
    pub fn with_power(mut self) -> Self {
        // SAFETY: a new descriptor, owned by the File made from it only; bind
        // reads an address of the length given.
        self.power = unsafe {
            let fd = socket(AF_NETLINK, SOCK_DGRAM | O_NONBLOCK | O_CLOEXEC, NETLINK_KOBJECT_UEVENT);
            (fd >= 0).then(|| File::from_raw_fd(fd)).filter(|_| {
                let address = NetlinkAddress { family: AF_NETLINK as u16, pad: 0, pid: 0, groups: KERNEL_EVENTS };
                bind(fd, &address, size_of::<NetlinkAddress>() as u32) == 0
            })
        };
        self
    }

    /// Follows the folders as they come and go: call it before each look, so
    /// that what happens during the look ends the next wait. False when a
    /// folder cannot be watched: the caller keeps looking by itself.
    pub fn watch(&mut self) -> bool {
        let Some(inotify) = self.inotify.as_ref().map(AsRawFd::as_raw_fd) else { return false };
        // a folder made meanwhile changes the answer: ask again
        for _ in 0..8 {
            let Some(wanted) = folders(&self.targets) else { return false };
            let mut watched = BTreeMap::new();
            for (folder, names) in &wanted {
                let Ok(path) = CString::new(folder.as_os_str().as_bytes()) else { return false };
                // SAFETY: a valid descriptor and a string that ends in NUL. The
                // same folder again gives the same watch, not one more.
                let watch = unsafe {
                    inotify_add_watch(inotify, path.as_ptr(), IN_CREATE | IN_MOVED_TO | IN_CLOSE_WRITE | IN_ONLYDIR)
                };
                if watch < 0 {
                    return false;
                }
                watched.insert(watch, names.clone());
            }
            for old in self.watched.keys().filter(|w| !watched.contains_key(w)) {
                // SAFETY: plain numbers; a watch that is gone is an error, no more.
                unsafe { inotify_rm_watch(inotify, *old) };
            }
            self.watched = watched;
            if folders(&self.targets).is_some_and(|now| now == wanted) {
                return true;
            }
        }
        false
    }

    /// True as soon as something that matters happened, false after `limit`.
    pub fn wait(&mut self, limit: Duration) -> bool {
        let end = Instant::now() + limit;
        loop {
            let left = end.saturating_duration_since(Instant::now());
            if left.is_zero() {
                return false;
            }
            let fd = |f: &Option<File>| f.as_ref().map_or(-1, AsRawFd::as_raw_fd);
            let mut fds = [
                PollFd { fd: fd(&self.inotify), events: POLLIN, revents: 0 },
                PollFd { fd: fd(&self.power), events: POLLIN, revents: 0 },
                // the kernel reports a changed mount table this way
                PollFd { fd: fd(&self.mounts), events: POLLPRI, revents: 0 },
            ];
            // rounded up: a rest under a millisecond would spin
            let timeout = c_int::try_from(left.as_millis() + 1).unwrap_or(c_int::MAX);
            // SAFETY: an array of pollfd, alive during the call; poll skips a
            // negative descriptor.
            unsafe { poll(fds.as_mut_ptr(), fds.len() as c_ulong, timeout) };
            let mounted = fds[2].revents != 0;
            // both, always: neither may stay readable
            let (files, power) = (self.files_changed(), self.power_changed());
            if mounted || files || power {
                return true;
            }
        }
    }

    /// Reads every waiting file event.
    fn files_changed(&mut self) -> bool {
        const HEADER: usize = 16;
        let mut buffer = [0u8; 4096];
        let mut found = false;
        while let Some(Ok(length)) = self.inotify.as_mut().map(|f| f.read(&mut buffer)) {
            let mut rest = &buffer[..length];
            if rest.is_empty() {
                break;
            }
            while rest.len() >= HEADER {
                let number = |at: usize| u32::from_ne_bytes([rest[at], rest[at + 1], rest[at + 2], rest[at + 3]]);
                let (watch, mask, length) = (number(0) as c_int, number(4), number(12) as usize);
                let end = (HEADER + length).min(rest.len());
                let name = rest[HEADER..end].split(|b| *b == 0).next().unwrap_or_default();
                found |= mask & IN_Q_OVERFLOW != 0
                    || match self.watched.get(&watch) {
                        None => false,
                        Some(None) => true,
                        // IN_IGNORED: the folder itself is gone
                        Some(Some(names)) => mask & IN_IGNORED != 0 || names.contains(OsStr::from_bytes(name)),
                    };
                rest = &rest[end..];
            }
        }
        found
    }

    /// Reads every waiting event of the kernel.
    fn power_changed(&mut self) -> bool {
        const POWER: &[u8] = b"SUBSYSTEM=power_supply";
        const NO_BUFFER_SPACE: i32 = 105;
        let mut buffer = [0u8; 8192];
        let mut found = false;
        while let Some(socket) = &mut self.power {
            match socket.read(&mut buffer) {
                Ok(n) if n > 0 => found |= buffer[..n].split(|b| *b == 0).any(|word| word == POWER),
                // too many events at once, some were lost: maybe one of ours
                Err(error) if error.raw_os_error() == Some(NO_BUFFER_SPACE) => found = true,
                Err(error) if error.kind() == ErrorKind::WouldBlock => break,
                Err(error) if error.kind() == ErrorKind::Interrupted => {}
                // the socket is of no use any more: the caller's own check goes on
                _ => self.power = None,
            }
        }
        found
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;

    const NOW: Duration = Duration::from_millis(50);

    #[test]
    fn only_the_awaited_names_end_the_wait() {
        let home = std::env::temp_dir().join(format!("raye-waiter-{}", std::process::id()));
        fs::create_dir_all(&home).unwrap();
        let mut waiter =
            Waiter::new(vec![Target::File(home.join("a/b/file")), Target::Inside(home.join("folder"))]);
        assert!(waiter.watch());
        fs::write(home.join("other"), "x").unwrap();
        assert!(!waiter.wait(NOW), "another file of the closest folder");
        fs::create_dir_all(home.join("a/b")).unwrap();
        assert!(waiter.wait(NOW), "a folder on the way");
        assert!(waiter.watch());
        fs::write(home.join("a/b/other"), "x").unwrap();
        assert!(!waiter.wait(NOW), "another file beside it");
        fs::write(home.join("a/b/file"), "x").unwrap();
        assert!(waiter.wait(NOW), "the file");
        fs::create_dir(home.join("folder")).unwrap();
        assert!(waiter.wait(NOW), "the folder");
        assert!(waiter.watch());
        fs::write(home.join("folder/any"), "x").unwrap();
        assert!(waiter.wait(NOW), "anything in the folder");
        // taken away and made again
        fs::remove_dir_all(home.join("a")).unwrap();
        assert!(waiter.wait(NOW), "the folder is gone");
        assert!(waiter.watch());
        fs::create_dir_all(home.join("a/b")).unwrap();
        assert!(waiter.wait(NOW), "the folder is back");
        assert!(waiter.watch());
        fs::write(home.join("a/b/file"), "x").unwrap();
        assert!(waiter.wait(NOW), "the file is back");
        fs::remove_dir_all(&home).unwrap();
    }
}
