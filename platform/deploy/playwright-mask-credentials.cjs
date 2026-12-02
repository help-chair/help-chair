const { readFileSync } = require('node:fs')

// Playwright incluye el valor de locator.fill() en el título que usa el reporte HTML.
const credentials = [process.env.E2E_USER, process.env.E2E_PASSWORD]
  .filter(Boolean)
  .flatMap((value) => [value, value.replaceAll('\n', '\\n')])
  .sort((a, b) => b.length - a.length)

function mask(text) {
  for (const value of credentials) {
    text = text?.replaceAll(value, '[oculto]')
  }
  return text
}

function maskError(error) {
  if (!error) return
  for (const field of ['message', 'stack', 'value', 'snippet']) {
    if (typeof error[field] === 'string') error[field] = mask(error[field])
  }
  maskError(error.cause)
}

function maskStep(step) {
  step.title = mask(step.title)
  step.subtitle = mask(step.subtitle)
  maskError(step.error)
  step.steps.forEach(maskStep)
}

function maskAttachment(attachment) {
  if (!attachment.contentType.startsWith('text/')) return
  const { path, body } = attachment
  // El contexto de fallo puede incluir texto de la página. Publicar solo la copia filtrada.
  delete attachment.path
  delete attachment.body
  const content = body?.toString() ?? (path ? readFileSync(path, 'utf8') : '')
  attachment.body = Buffer.from(mask(content))
}

module.exports = class MaskCredentialsReporter {
  onError(error) {
    maskError(error)
  }

  onTestEnd(_test, result) {
    result.steps.forEach(maskStep)
    result.errors.forEach(maskError)
    result.attachments.forEach(maskAttachment)
    for (const stream of ['stdout', 'stderr']) {
      result[stream] = result[stream].map((chunk) => mask(chunk.toString()))
    }
  }
}
