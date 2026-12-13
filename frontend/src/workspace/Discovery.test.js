import { expect, it } from 'vitest'

import { filtersFrom, queryParams } from './Discovery'

it('preserves explicit eligibility answers and encodes multiple skills', () => {
  const filters = filtersFrom({
    keywords: 'C++ & CLI', location: '', skills: 'Python, SQL, ', fresher: 'false', hiring: 'true',
  })
  expect(filters).toEqual({ keywords: 'C++ & CLI', skills: ['Python', 'SQL'], fresher: false, hiring: true })
  const query = queryParams(filters)
  expect(query.get('keywords')).toBe('C++ & CLI')
  expect(query.getAll('skills')).toEqual(['Python', 'SQL'])
  expect(query.get('fresher')).toBe('false')
  expect(query.has('location')).toBe(false)
})

it('accepts reviewed structured filters and preserves intentionally false settings', () => {
  expect(filtersFrom({ skills: ['Java'], fresher: false, arrangement: null })).toEqual({
    skills: ['Java'], fresher: false,
  })
})
