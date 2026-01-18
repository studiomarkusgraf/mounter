# Changelog

## Version 2.0 - Local Partition Support

### New Features

#### Local Partition Management
- Added new "Local Partitions" tab for managing local disk partition mounts
- Automatic detection of available partitions using `lsblk`
- Support for multiple filesystem types: ext4, ext3, ext2, ntfs, vfat, exfat, xfs, btrfs, f2fs
- UUID-based device identification for stable mounting across reboots

#### Password-less Mounting
- Configure local partitions to mount without sudo/password prompts
- "user" option allows regular users to mount/unmount partitions
- "noauto" option prevents boot-time mounting that requires authentication
- Integrated file manager support with `x-gvfs-show` option

### UI Improvements
- Renamed application to "Mount Manager - Network & Local Partitions"
- Tabbed interface separating network shares and local partitions
- Separate toolbars and controls for each mount type
- Information panel explaining password-less mounting configuration
- Enhanced partition selection with detected device information (size, filesystem, label)

### Technical Changes
- Added `FstabManager.get_local_entries()` method to filter local filesystem mounts
- Added `FstabManager.get_available_partitions()` to detect system partitions
- New `LocalPartitionDialog` class for partition-specific configuration
- Separate handler methods for Samba and local partition operations
- Support for blkid UUID lookup for converting device paths to UUIDs

### Documentation
- Comprehensive README updates explaining password-less mounting
- Examples for common filesystem configurations (ntfs, vfat, ext4)
- Security considerations for both network and local mounts
- Step-by-step guide for configuring password-less partition access

### Compatibility
- Maintains full backward compatibility with existing Samba/CIFS configurations
- All existing fstab entries remain unchanged
- Automatic backups continue to protect against configuration errors

## Version 1.0 - Initial Release

- Basic Samba/CIFS mount management
- Add, edit, delete network mounts
- Visual fstab editing with automatic backups
- Mount testing functionality
- Root privilege checks and warnings
