#!/bin/sh
iptables -C DOCKER-USER -m conntrack --ctstate ESTABLISHED,RELATED -j RETURN 2>/dev/null || iptables -I DOCKER-USER 1 -m conntrack --ctstate ESTABLISHED,RELATED -j RETURN
# Only nginx-public (10.20.20.10) and localhost may reach Vaultwarden 8443.
iptables -C DOCKER-USER -p tcp -m conntrack --ctorigdstport 8443 -s 10.20.20.10 -j RETURN 2>/dev/null || iptables -I DOCKER-USER 2 -p tcp -m conntrack --ctorigdstport 8443 -s 10.20.20.10 -j RETURN
iptables -C DOCKER-USER -p tcp -m conntrack --ctorigdstport 8443 -s 127.0.0.0/8 -j RETURN 2>/dev/null || iptables -I DOCKER-USER 3 -p tcp -m conntrack --ctorigdstport 8443 -s 127.0.0.0/8 -j RETURN
iptables -C DOCKER-USER -p tcp -m conntrack --ctorigdstport 8443 -j DROP 2>/dev/null || iptables -I DOCKER-USER 4 -p tcp -m conntrack --ctorigdstport 8443 -j DROP
