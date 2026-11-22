// One app, two public addresses: diabetes.haricot.dev and fitness.haricot.dev.
// The hostname decides which side is shown; everything else (API, data) is shared.

export const isFitnessSite = window.location.hostname.startsWith('fitness.')

export const SITE_NAME = isFitnessSite ? 'Fitness' : 'Diabetes'

/** Address of the other side, for links between them (same scheme and domain). */
export function otherSiteUrl(): string {
  const { protocol, hostname, port } = window.location
  const swapped = isFitnessSite
    ? hostname.replace(/^fitness\./, 'diabetes.')
    : hostname.replace(/^diabetes\./, 'fitness.')
  return `${protocol}//${swapped}${port ? `:${port}` : ''}/`
}
