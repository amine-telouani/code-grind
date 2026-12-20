# CodeGrind: the app plus a judge for Python, JavaScript, Java, C, C++, Rust and C#.
#
# Two stages:
#   toolchains  all compilers and runtimes; GitHub Codespaces builds this one (.devcontainer/)
#   app         (default) the deployable server, run as an unprivileged user
#
#   docker build -t codegrind .
#   docker run -p 8080:8080 -e CODEGRIND_PASSWORD='a-long-random-password' codegrind
#
# The app stage refuses to start without CODEGRIND_PASSWORD: it runs submitted code,
# so it must never be reachable without a login. Give it at least 1 GB RAM.

FROM rust:1-slim-bookworm AS rust

FROM mcr.microsoft.com/dotnet/sdk:8.0-bookworm-slim AS toolchains

RUN apt-get update \
 && apt-get install -y --no-install-recommends python3 nodejs openjdk-17-jdk-headless gcc g++ libc6-dev \
      ca-certificates git procps \
 && rm -rf /var/lib/apt/lists/*

# Rust toolchain from the official image (no curl | sh)
COPY --from=rust /usr/local/cargo /usr/local/cargo
COPY --from=rust /usr/local/rustup /usr/local/rustup

ENV RUSTUP_HOME=/usr/local/rustup \
    CARGO_HOME=/usr/local/cargo \
    PATH=/usr/local/cargo/bin:$PATH \
    DOTNET_CLI_TELEMETRY_OPTOUT=1 \
    DOTNET_NOLOGO=1 \
    DOTNET_SKIP_FIRST_TIME_EXPERIENCE=1 \
    PYTHONUNBUFFERED=1


FROM toolchains AS app

ENV HOST=0.0.0.0 \
    PORT=8080

# Run as an unprivileged user; app files stay owned by root (read-only to the judge).
RUN useradd --create-home --uid 10001 app
WORKDIR /app
COPY . .
RUN mkdir -p cache && chown -R app:app cache
USER app
ENV HOME=/home/app

# Fails the build if any language is broken; also warms the C++ header and C# project caches.
RUN python3 tools/selftest.py --strict

EXPOSE 8080
CMD ["python3", "server.py", "--no-browser"]
