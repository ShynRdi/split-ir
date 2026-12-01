FROM debian:13
RUN printf '#!/bin/sh\nexit 101\n' >/usr/sbin/policy-rc.d \
 && chmod 755 /usr/sbin/policy-rc.d \
 && apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    bash iproute2 nftables python3 curl ca-certificates openssl wireguard-tools openvpn \
    ppp pptpd pptp-linux xl2tpd procps kmod dnsmasq-base dnsutils \
 && rm -rf /var/lib/apt/lists/*
# No daemon is started at build time. CI starts test peers in isolated namespaces.
