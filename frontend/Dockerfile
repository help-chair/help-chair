# Imagen: ghcr.io/help-chair/hc-frontend
# UNA sola imagen para todos los ambientes y empresas: no se incrusta ninguna URL al construir.
# La configuración de tiempo de ejecución (BASE_DOMAIN) se genera al arrancar en /config.json
# (ver docker/40-hc-config.sh) y la API se consume con rutas relativas (/api/...).
#   podman run -p 8080:8080 -e BASE_DOMAIN=help-chair.com ghcr.io/help-chair/hc-frontend:dev
FROM docker.io/library/node:22-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build

# nginx-unprivileged (Alpine 3.24 con soporte, #552): corre como usuario no root (UID 101) en > 1024
FROM docker.io/nginxinc/nginx-unprivileged:mainline-alpine@sha256:b5047b9b76845eac124358373c6852377c52e4b05834a47647e955dd91cb8f1e
USER root
RUN apk upgrade --no-cache
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
COPY docker/40-hc-config.sh /docker-entrypoint.d/40-hc-config.sh
RUN chmod 755 /docker-entrypoint.d/40-hc-config.sh \
 && chown -R nginx:nginx /usr/share/nginx/html
USER nginx
ENV BASE_DOMAIN=localhost
EXPOSE 8080
