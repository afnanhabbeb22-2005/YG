import { describe, expect, it } from 'vitest'
import { evidenceBox } from './DocumentViewer'

describe('viewer source coordinates', () => {
  it('maps a stored xyxy box to width and height without modifying its origin', () => {
    expect(evidenceBox([125, 48, 325, 148])).toEqual([125, 48, 200, 100])
  })
  it('uses a polygon bounding box in source image coordinates', () => {
    expect(evidenceBox([[10, 20], [40, 18], [44, 60], [12, 62]])).toEqual([10, 18, 34, 44])
  })
  it('does not invent a position for empty, degenerate or malformed geometry', () => {
    expect(evidenceBox(null)).toBeNull()
    expect(evidenceBox([10, 10, 10, 20])).toBeNull()
    expect(evidenceBox([[1, 2], [3]])).toBeNull()
  })
})
