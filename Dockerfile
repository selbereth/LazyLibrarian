# selbereth build: the linuxserver.io LazyLibrarian image (s6, calibre/ffmpeg mods, unrar)
# with this fork's source copied over /app/lazylibrarian.
ARG BASE=lscr.io/linuxserver/lazylibrarian:latest
FROM ${BASE}
COPY . /app/lazylibrarian/
RUN rm -rf /app/lazylibrarian/.git /app/lazylibrarian/.github /app/lazylibrarian/Dockerfile
