"""
Task: Kiwix Offline Knowledge Archive Provisioning (LXC 270 on vmbr1)
Targets: kiwix (10.10.10.27)
"""

from pyinfra.operations import files, server, systemd

# 1. Deploy the native Kiwix installer from Project 17
files.put(
    name="Deploy /usr/local/sbin/kiwix-install.sh",
    src="projects/17-kiwix-offline-archive/deploy/install.sh",
    dest="/usr/local/sbin/kiwix-install.sh",
    user="root",
    group="root",
    mode="755",
)

# 2. Install/update kiwix-tools and the systemd unit
server.shell(
    name="Install native Kiwix server",
    commands=["/usr/local/sbin/kiwix-install.sh"],
)

# 3. Ensure the service remains enabled and running
systemd.service(
    name="Ensure Kiwix service is running",
    service="kiwix",
    running=True,
    enabled=True,
)
