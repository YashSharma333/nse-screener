import { switchSource } from './SourceSwitch'
import { sampleCatalog } from '@/model/samples/catalog'
import type { FieldNode, IndexNode } from '@/model/tree'

const catalog = sampleCatalog()

describe('switchSource round trip', () => {
  it('keeps days_ago and a name both sides have; a field the index lacks falls back to its first', () => {
    const price: FieldNode = { type: 'field', name: 'close', days_ago: 3 }
    const index = switchSource(price, catalog) as IndexNode
    expect(index).toEqual({ type: 'index', index: 'NIFTY 500', name: 'close', days_ago: 3 })
    expect(switchSource(index, catalog)).toEqual(price)
    // volume has no index counterpart: the trip loses it (index_fields[0] is used)
    const volume = switchSource({ type: 'field', name: 'volume' }, catalog) as IndexNode
    expect(volume.name).toBe(catalog.index_fields[0])
    const back = switchSource(volume, catalog) as FieldNode
    expect(back.name).toBe(catalog.index_fields[0])
  })
  it('loses the chosen index (back to a price keeps no index)', () => {
    const other: IndexNode = { type: 'index', index: 'NIFTY 50', name: 'high' }
    expect(switchSource(other, catalog)).toEqual({ type: 'field', name: 'high' })
  })
  it('offers nothing when the catalog lists no index', () => {
    expect(switchSource({ type: 'field', name: 'close' }, { ...catalog, indexes: [] })).toBeNull()
  })
})
