{{/*
Todos los servicios, con sus valores ya combinados. Devuelve YAML: se usa como
  {{ $services := include "stack.services" . | fromYaml }}
Prioridad: defaults  <  services/<nombre>.yaml  <  serviceOverrides.<nombre>
*/}}
{{- define "stack.services" -}}
{{- $root := . -}}
{{- $out := dict -}}
{{- range $path, $_ := .Files.Glob "services/*.yaml" -}}
{{- $svc := $root.Files.Get $path | fromYaml -}}
{{- $expected := base $path | trimSuffix ".yaml" -}}
{{- if ne (toString $svc.name) $expected -}}
{{- fail (printf "%s: 'name' debe ser %q (el mismo que el nombre del archivo)" $path $expected) -}}
{{- end -}}
{{- if not $svc.port -}}
{{- fail (printf "%s: falta 'port'" $path) -}}
{{- end -}}
{{- $over := get (default dict $root.Values.serviceOverrides) $expected | default dict -}}
{{- $merged := mustMergeOverwrite (deepCopy $root.Values.defaults) $svc $over -}}
{{- $_ := set $out $expected $merged -}}
{{- end -}}
{{- toYaml $out -}}
{{- end -}}

{{/* Etiquetas comunes. Parámetros: root, name, component */}}
{{- define "stack.labels" -}}
app.kubernetes.io/name: {{ .name }}
app.kubernetes.io/instance: {{ .root.Values.global.tenantId | quote }}
app.kubernetes.io/component: {{ .component }}
app.kubernetes.io/part-of: help-chair
app.kubernetes.io/managed-by: {{ .root.Release.Service }}
helm.sh/chart: {{ printf "%s-%s" .root.Chart.Name .root.Chart.Version | quote }}
{{- end -}}

{{/* Etiquetas del selector (inmutables). Parámetros: root, name */}}
{{- define "stack.selector" -}}
app.kubernetes.io/name: {{ .name }}
app.kubernetes.io/instance: {{ .root.Values.global.tenantId | quote }}
{{- end -}}

{{/* Imagen del servicio: <registro>/<repositorio>:<etiqueta> */}}
{{- define "stack.image" -}}
{{- $tag := default (required "global.imageTag es obligatorio (usa --set global.imageTag=<sha-del-commit>)" .root.Values.global.imageTag) .svc.image.tag -}}
{{- printf "%s/%s:%s" .root.Values.global.imageRegistry (required (printf "%s: falta image.repository" .name) .svc.image.repository) $tag -}}
{{- end -}}

{{- define "stack.secretName" -}}
{{- default (printf "%s-secret" .name) .svc.secretName -}}
{{- end -}}

{{- define "stack.dbUser" -}}{{- default .name .svc.db.user -}}{{- end -}}
{{- define "stack.dbName" -}}{{- default .name .svc.db.name -}}{{- end -}}

{{/* Variables no secretas del servicio (ConfigMap). Todo se convierte en texto. */}}
{{- define "stack.appConfig" -}}
{{- $root := .root -}}
{{- $svc := .svc -}}
{{- $defaultHost := printf "%s.%s" $root.Values.global.tenantId $root.Values.global.baseDomain -}}
{{- $rawHosts := ternary $defaultHost $svc.allowedHosts (eq $svc.allowedHosts "*") -}}
{{- $hosts := printf "%s,%s,localhost,127.0.0.1" $rawHosts .name -}}
{{- $cfg := dict "SERVICE_NAME" .name "PORT" (toString (int $svc.port)) "DEBUG" (toString $svc.debug) "LOG_LEVEL" $svc.logLevel "ALLOWED_HOSTS" $hosts "WEB_CONCURRENCY" (toString (int $svc.workers)) "TENANT_ID" $root.Values.global.tenantId "EMPRESA_ID" $root.Values.global.tenantId -}}
{{- if $root.Values.broker.enabled -}}
{{- $url := default "nats://broker:4222" $root.Values.broker.url -}}
{{- if $root.Values.broker.tls.enabled -}}
{{- $url = default "tls://broker:4222" $root.Values.broker.url -}}
{{- if not (hasPrefix "tls://" $url) -}}{{- fail "broker.url requiere tls:// cuando TLS está activo" -}}{{- end -}}
{{- end -}}
{{- $_ := set $cfg "BROKER_URL" $url -}}
{{- end -}}
{{- if $root.Values.mailpit.enabled -}}
{{- $_ := set $cfg "EMAIL_HOST" "mailpit" -}}
{{- $_ := set $cfg "EMAIL_PORT" "1025" -}}
{{- else if $root.Values.smtp.host -}}
{{- $_ := set $cfg "EMAIL_HOST" $root.Values.smtp.host -}}
{{- $_ := set $cfg "EMAIL_PORT" (toString (int $root.Values.smtp.port)) -}}
{{- end -}}
{{- range $k, $v := (default dict $svc.env) -}}
{{- if or (has $k (list "DATABASE_URL" "SECRET_KEY" "POSTGRES_PASSWORD" "JWT_PRIVATE_KEY" "EMAIL_HOST_USER" "EMAIL_HOST_PASSWORD" "SERVICE_ACCOUNT_PASSWORD")) (regexMatch "(?i)(password|secret|token|private_key)$" $k) -}}
{{- fail (printf "%s: %s debe usar secretEnv/Secret externo, nunca env/ConfigMap" .name $k) -}}
{{- end -}}
{{- $_ := set $cfg $k (toString $v) -}}
{{- end -}}
{{- if and $root.Values.broker.enabled $root.Values.broker.tls.enabled $svc.brokerClient -}}
{{- if not (hasPrefix "tls://" (get $cfg "BROKER_URL")) -}}{{- fail "BROKER_URL requiere tls:// en modo seguro" -}}{{- end -}}
{{- end -}}
{{- if and $root.Values.broker.tls.enabled $svc.brokerClient -}}
{{- $_ := required (printf "%s: brokerTlsSecret obligatorio" .name) $svc.brokerTlsSecret -}}
{{- $_ := set $cfg "BROKER_TLS_ENABLED" "true" -}}
{{- $_ := set $cfg "BROKER_TLS_CA" "/etc/broker-tls/ca.crt" -}}
{{- $_ := set $cfg "BROKER_TLS_CERT" "/etc/broker-tls/tls.crt" -}}
{{- $_ := set $cfg "BROKER_TLS_KEY" "/etc/broker-tls/tls.key" -}}
{{- end -}}
{{- toYaml $cfg -}}
{{- end -}}

{{/* Variables secretas y DATABASE_URL (sirve para el contenedor y para el initContainer) */}}
{{- define "stack.appEnv" -}}
{{- $secret := include "stack.secretName" . -}}
- name: SECRET_KEY
  valueFrom:
    secretKeyRef:
      name: {{ $secret }}
      key: SECRET_KEY
{{- if .svc.db.enabled }}
- name: POSTGRES_PASSWORD
  valueFrom:
    secretKeyRef:
      name: {{ $secret }}
      key: POSTGRES_PASSWORD
- name: DATABASE_URL
  {{- if .svc.externalRuntimeSecret }}
  valueFrom:
    secretKeyRef:
      name: {{ $secret }}
      key: DATABASE_URL
  {{- else }}
  value: {{ printf "postgresql://%s:$(POSTGRES_PASSWORD)@%s-db:5432/%s" (include "stack.dbUser" .) .name (include "stack.dbName" .) | quote }}
  {{- end }}
{{- end }}
{{- if .svc.serviceAccount }}
- name: SERVICE_ACCOUNT_PASSWORD
  valueFrom:
    secretKeyRef:
      name: service-account
      key: PASSWORD
{{- end }}
{{- if .svc.jwtKey }}
- name: JWT_PRIVATE_KEY
  valueFrom:
    secretKeyRef:
      name: access-jwt
      key: JWT_PRIVATE_KEY
{{- end }}
{{- if and (eq .name "access") .root.Values.adminActivation.enabled }}
- name: PROVISIONER_TOKEN
  valueFrom:
    secretKeyRef:
      name: access-provisioner
      key: PASSWORD
{{- end }}
{{- range (.svc.secretEnv | default list) }}
{{- if and $.root.Values.adminActivation.enabled (eq .name "PROVISIONER_TOKEN") }}
{{- fail "PROVISIONER_TOKEN se administra con adminActivation cuando está habilitado" }}
{{- end }}
{{- if has .name (list "SECRET_KEY" "DATABASE_URL" "POSTGRES_PASSWORD" "JWT_PRIVATE_KEY" "SERVICE_ACCOUNT_PASSWORD") }}
{{- fail "secretEnv no debe duplicar las variables reservadas del chart" }}
{{- end }}
- name: {{ required "secretEnv.name obligatorio" .name | quote }}
  valueFrom:
    secretKeyRef:
      name: {{ required "secretEnv.secret obligatorio" .secret | quote }}
      key: {{ required "secretEnv.key obligatorio" .key | quote }}
      {{- if .optional }}
      optional: true
      {{- end }}
{{- end }}
{{- end -}}

{{/* initContainer que espera a que las migraciones estén aplicadas (workers y jobs). Parámetros: image, name, svc, root */}}
{{- define "stack.waitMigrations" -}}
- name: wait-migrations
  image: {{ .image }}
  imagePullPolicy: {{ .root.Values.global.imagePullPolicy }}
  command: ["sh", "-c", "until python manage.py migrate --check >/dev/null 2>&1; do echo 'esperando las migraciones...'; sleep 3; done"]
  envFrom:
    - configMapRef:
        name: {{ .name }}-config
  env:
    {{- include "stack.appEnv" (dict "root" .root "name" .name "svc" .svc) | nindent 4 }}
  resources:
    {{- toYaml .svc.resources | nindent 4 }}
  securityContext:
    {{- toYaml .svc.containerSecurityContext | nindent 4 }}
{{- end -}}
