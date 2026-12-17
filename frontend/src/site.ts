// One app, three public addresses: diabetes.haricot.dev, fitness.haricot.dev and
// cheese.haricot.dev. The hostname decides which side is shown; the API is shared.

export type Site = 'diabetes' | 'fitness' | 'cheese'

const host = window.location.hostname

export const SITE: Site = host.startsWith('fitness.')
  ? 'fitness'
  : host.startsWith('cheese.')
    ? 'cheese'
    : 'diabetes'

export const isFitnessSite = SITE === 'fitness'
export const isCheeseSite = SITE === 'cheese'

export const SITE_NAME = { diabetes: 'Diabetes', fitness: 'Fitness', cheese: 'Cheese' }[SITE]

/** Address of the diabetes/fitness counterpart, for links between them (same scheme and domain). */
export function otherSiteUrl(): string {
  const { protocol, hostname, port } = window.location
  const swapped = isFitnessSite
    ? hostname.replace(/^fitness\./, 'diabetes.')
    : hostname.replace(/^diabetes\./, 'fitness.')
  return `${protocol}//${swapped}${port ? `:${port}` : ''}/`
}
