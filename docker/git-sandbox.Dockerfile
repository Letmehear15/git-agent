FROM alpine:3.21

RUN apk add --no-cache git

WORKDIR /repo

USER 1000:1000

ENTRYPOINT ["git"]