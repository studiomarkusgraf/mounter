#!/bin/bash
# Uninstallation script for Mount Manager

set -e

echo "Uninstalling Mount Manager..."

# Check if running as root
if [ "$EUID" -ne 0 ]; then 
    echo "Please run with sudo: sudo ./uninstall.sh"
    exit 1
fi

# Remove Python script
if [ -f /usr/local/bin/mount-manager ]; then
    echo "Removing application..."
    rm /usr/local/bin/mount-manager
fi

# Remove desktop file
if [ -f /usr/share/applications/mount-manager.desktop ]; then
    echo "Removing desktop launcher..."
    rm /usr/share/applications/mount-manager.desktop
fi

# Update desktop database
if command -v update-desktop-database &> /dev/null; then
    update-desktop-database /usr/share/applications/
fi

echo ""
echo "Uninstallation complete!"
echo ""
