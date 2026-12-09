# Jenkins de Help Chair (issue #85). Configuración como código: plugins.txt + casc.yaml.
FROM jenkins/jenkins:2.580.2-lts-jdk21

# Herramientas que necesitan los Jenkinsfile de los servicios (make lint test)
USER root
ARG KUBECTL_VERSION=v1.35.0
ARG HELM_VERSION=v3.16.4
RUN set -eux; arch="$(dpkg --print-architecture)"; \
    apt-get update; \
    apt-get install -y --no-install-recommends make openssl ca-certificates gnupg xz-utils; \
    curl -fsSLo /usr/local/bin/kubectl "https://dl.k8s.io/release/${KUBECTL_VERSION}/bin/linux/${arch}/kubectl"; \
    echo "$(curl -fsSL "https://dl.k8s.io/release/${KUBECTL_VERSION}/bin/linux/${arch}/kubectl.sha256")  /usr/local/bin/kubectl" | sha256sum -c -; \
    chmod 0755 /usr/local/bin/kubectl; \
    curl -fsSLo /tmp/helm.tgz "https://get.helm.sh/helm-${HELM_VERSION}-linux-${arch}.tar.gz"; \
    echo "$(curl -fsSL "https://get.helm.sh/helm-${HELM_VERSION}-linux-${arch}.tar.gz.sha256sum" | cut -d' ' -f1)  /tmp/helm.tgz" | sha256sum -c -; \
    tar -xzf /tmp/helm.tgz -C /usr/local/bin --strip-components=1 "linux-${arch}/helm"; \
    rm /tmp/helm.tgz; \
    curl -fsSL https://packages.cloud.google.com/apt/doc/apt-key.gpg | gpg --dearmor -o /usr/share/keyrings/cloud.google.gpg; \
    echo "deb [signed-by=/usr/share/keyrings/cloud.google.gpg] https://packages.cloud.google.com/apt cloud-sdk main" > /etc/apt/sources.list.d/google-cloud-sdk.list; \
    apt-get update; \
    apt-get install -y --no-install-recommends google-cloud-cli; \
    rm -rf /var/lib/apt/lists/*

# Pipeline de seguridad (#355): trivy (imágenes) y node/npm (npm audit). Checksums fijados aquí,
# no descargados del mismo servidor que el binario.
ARG TRIVY_VERSION=0.76.2
ARG TRIVY_SHA256_AMD64=bc0fc726e017b8927a62b2d3531d7a84ee01769daf5c99ed866dced54089fdbf
ARG TRIVY_SHA256_ARM64=ab9d51f86e6a5fb936f605faff6b593ac51bc378fff4d3e8b9d58358b9c367c3
ARG NODE_VERSION=22.23.5
ARG NODE_SHA256_AMD64=cdeb8670a0c81f51b4dc4ac61919f9b1ad917b304bf8221eb939570663d240f8
ARG NODE_SHA256_ARM64=2babb9eb5264860d540849f4b064a6fbdebcdc323657d9d382ce23d313fd5e09
RUN set -eux; arch="$(dpkg --print-architecture)"; \
    case "$arch" in \
      amd64) t_arch=64bit; t_sum="$TRIVY_SHA256_AMD64"; n_arch=x64; n_sum="$NODE_SHA256_AMD64" ;; \
      arm64) t_arch=ARM64; t_sum="$TRIVY_SHA256_ARM64"; n_arch=arm64; n_sum="$NODE_SHA256_ARM64" ;; \
      *) echo "arquitectura no soportada: $arch" >&2; exit 1 ;; \
    esac; \
    curl -fsSLo /tmp/trivy.tgz "https://github.com/aquasecurity/trivy/releases/download/v${TRIVY_VERSION}/trivy_${TRIVY_VERSION}_Linux-${t_arch}.tar.gz"; \
    echo "${t_sum}  /tmp/trivy.tgz" | sha256sum -c -; \
    tar -xzf /tmp/trivy.tgz -C /usr/local/bin trivy; \
    curl -fsSLo /tmp/node.txz "https://nodejs.org/dist/v${NODE_VERSION}/node-v${NODE_VERSION}-linux-${n_arch}.tar.xz"; \
    echo "${n_sum}  /tmp/node.txz" | sha256sum -c -; \
    tar -xJf /tmp/node.txz -C /usr/local --strip-components=1 --exclude='*/CHANGELOG.md' --exclude='*/README.md' --exclude='*/LICENSE'; \
    rm /tmp/trivy.tgz /tmp/node.txz; \
    trivy --version; node --version; npm --version

# Librerías del sistema que requiere Chromium para ejecutar Playwright E2E (#154)
ARG PLAYWRIGHT_VERSION=1.65.1
RUN npx --yes "playwright@${PLAYWRIGHT_VERSION}" install-deps chromium \
 && rm -rf /var/lib/apt/lists/* /root/.npm

COPY --from=ghcr.io/astral-sh/uv:0.13.9 /uv /uvx /usr/local/bin/
USER jenkins

# Sin asistente web inicial: todo se configura desde casc.yaml
ENV JAVA_OPTS="-Djenkins.install.runSetupWizard=false" \
    CASC_JENKINS_CONFIG=/usr/share/jenkins/casc.yaml

COPY plugins.txt /usr/share/jenkins/ref/plugins.txt
RUN jenkins-plugin-cli --plugin-file /usr/share/jenkins/ref/plugins.txt
COPY casc.yaml /usr/share/jenkins/casc.yaml
