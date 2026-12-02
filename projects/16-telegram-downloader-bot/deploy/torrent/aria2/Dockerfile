FROM alpine:3.20
RUN apk add --no-cache aria2 tini && adduser -D -u 1000 dl
COPY entrypoint.sh /entrypoint.sh
USER 1000:1000
ENTRYPOINT ["/sbin/tini", "--", "/entrypoint.sh"]
