FROM node:24-alpine@sha256:0b019592717d952c939500c73f855a8441f7b6d0b9ad4b4cdcaf086c7de477c4 AS build
WORKDIR /app
RUN apk add --no-cache python3 alpine-sdk git && corepack enable
ADD --checksum=sha256:c30d644c075fe6c87b1c0f90db15010f76d2bd70ae7cd14706469cd85f8fde3b https://codeload.github.com/zImPatrick/cobalt/tar.gz/b560379b4991b8cd7ff7f17f324a19a7cc207239 /source.tgz
COPY compat.patch /compat.patch
RUN tar xzf /source.tgz --strip-components=1 && git apply --unidiff-zero /compat.patch
# version-info reads Git files. Never send controller Git configuration to the builder.
RUN mkdir -p .git/logs && echo "ref: refs/heads/meowing.de" > .git/HEAD && \
    echo "url = https://github.com/zImPatrick/cobalt.git" > .git/config && \
    echo "build b560379b4991b8cd7ff7f17f324a19a7cc207239" > .git/logs/HEAD
RUN --mount=type=cache,target=/pnpm/store pnpm install --store-dir=/pnpm/store --frozen-lockfile
RUN pnpm --filter @imput/cobalt-api deploy --legacy --prod /release/api && cp -r .git /release/api/
ARG WEB_HOST
ARG WEB_DEFAULT_API
RUN pnpm --filter @imput/cobalt-web build && mv web/build /release/web
RUN mkdir -p /release/api-runtime/usr/local/bin /release/api-runtime/usr/lib && \
    cp /usr/local/bin/node /release/api-runtime/usr/local/bin/ && \
    cp -L /usr/lib/libstdc++.so.6 /usr/lib/libgcc_s.so.1 /release/api-runtime/usr/lib/
COPY --chmod=644 smoke.mjs /app/
WORKDIR /release/api
USER node
RUN --network=none node_modules/ffmpeg-static/ffmpeg -version && node /app/smoke.mjs
USER root
RUN mkdir /out && for part in api api-runtime web; do tar czf /out/$part.tgz -C /release/$part . || exit 1; done
FROM scratch
COPY --from=build /out/ /
