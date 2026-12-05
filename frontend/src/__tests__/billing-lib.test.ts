import { featureLabel, formatCents, formatDate, redirectTo, usageMeter } from '@/lib/billing'

describe('formatCents', () => {
  it('formats minor units as a currency amount', () => {
    expect(formatCents(14900, 'usd')).toBe('$149.00')
    expect(formatCents(199900, 'USD')).toBe('$1,999.00')
  })

  it('uses US dollars when no currency is given, and reads other currencies', () => {
    expect(formatCents(500, '')).toBe('$5.00')
    expect(formatCents(500, 'eur')).toBe('€5.00')
  })
})

describe('usageMeter', () => {
  it('marks a missing cap as unlimited with no fill', () => {
    expect(usageMeter(5, null)).toEqual({ used: 5, limit: null, percent: 0, unlimited: true })
  })

  it('fills the meter by the share of the allowance used, rounded', () => {
    expect(usageMeter(1, 3)).toEqual({ used: 1, limit: 3, percent: 33, unlimited: false })
    expect(usageMeter(40, 3000)).toEqual({ used: 40, limit: 3000, percent: 1, unlimited: false })
  })

  it('caps the fill at 100 percent when usage is over the allowance', () => {
    expect(usageMeter(300, 100)).toEqual({ used: 300, limit: 100, percent: 100, unlimited: false })
  })

  it('shows a zero allowance as full once anything is used, and empty when nothing is', () => {
    expect(usageMeter(0, 0)).toEqual({ used: 0, limit: 0, percent: 0, unlimited: false })
    expect(usageMeter(2, 0)).toEqual({ used: 2, limit: 0, percent: 100, unlimited: false })
    expect(usageMeter(2, -1).percent).toBe(100)
  })
})

describe('featureLabel', () => {
  it('names a known feature in words a workspace owner reads', () => {
    expect(featureLabel('outbound_calls')).toBe('Outbound calling')
    expect(featureLabel('crm')).toBe('CRM')
  })

  it('shows an unknown feature key as it is', () => {
    expect(featureLabel('sso')).toBe('sso')
  })
})

describe('formatDate', () => {
  const short = (value: Date) => value.toLocaleDateString('en-US', { year: 'numeric', month: 'short', day: 'numeric' })

  it('shows a dash for a missing or empty value', () => {
    expect(formatDate(null)).toBe('—')
    expect(formatDate(undefined)).toBe('—')
    expect(formatDate('')).toBe('—')
  })

  it('shows a dash for a value that is not a date', () => {
    expect(formatDate('not a date')).toBe('—')
  })

  it('reads a timestamp without a zone as UTC', () => {
    expect(formatDate('2026-12-31T12:00:00')).toBe('Dec 31, 2026')
  })

  it('honours a zone that is already on the timestamp', () => {
    expect(formatDate('2026-12-31T12:00:00Z')).toBe('Dec 31, 2026')
    expect(formatDate('2026-12-31T12:00:00z')).toBe('Dec 31, 2026')
    expect(formatDate('2026-12-31T12:00:00+00:00')).toBe('Dec 31, 2026')
    expect(formatDate('2026-12-31T23:30:00-05:00')).toBe(short(new Date('2026-12-31T23:30:00-05:00')))
    expect(formatDate('2026-12-31T23:30:00-0500')).toBe(short(new Date('2026-12-31T23:30:00-05:00')))
  })
})

describe('redirectTo', () => {
  const realLocation = window.location

  afterEach(() => {
    Object.defineProperty(window, 'location', { configurable: true, value: realLocation })
  })

  it('sends the browser to the given URL', () => {
    const assign = jest.fn()
    Object.defineProperty(window, 'location', { configurable: true, value: { assign } })

    redirectTo('https://checkout.stripe.test/session_1')

    expect(assign).toHaveBeenCalledWith('https://checkout.stripe.test/session_1')
  })
})
