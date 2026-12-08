{{- define "renovate.jobSpec" -}}
ttlSecondsAfterFinished: 86400
activeDeadlineSeconds: 6300
backoffLimit: 6
template:
  metadata:
    labels:
      app: renovate
  spec:
    serviceAccountName: renovate
    restartPolicy: Never
    containers:
      - name: renovate
        image: {{ printf "%s:%s" .image.repository .image.tag | quote }}
        imagePullPolicy: IfNotPresent
        env:
          - name: RENOVATE_CONFIG_FILE
            value: /usr/src/app/config.json
          - name: TZ
            value: {{ default "Europe/Berlin" .instance.timeZone | quote }}
          - name: LOG_LEVEL
            value: {{ default "info" .instance.logLevel | quote }}
        envFrom:
          - secretRef:
              name: renovate-{{ .name }}-secret
        volumeMounts:
          - name: config
            mountPath: /usr/src/app/config.json
            subPath: config.json
          - name: cache
            mountPath: /tmp/renovate
    volumes:
      - name: config
        configMap:
          name: renovate-{{ .name }}-config
      - name: cache
        persistentVolumeClaim:
          claimName: renovate-{{ .name }}-cache
    securityContext:
      fsGroup: 1000
    terminationGracePeriodSeconds: 6300
{{- end }}
