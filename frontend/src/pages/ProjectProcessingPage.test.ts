import { describe, expect, it } from 'vitest'
import { schemaColumns } from './ProjectProcessingPage'
import type { FieldDefinition } from '../types/api'

describe('dynamic client schema columns', () => {
  it('flattens arbitrary nested and repeated fields without fixed domain columns', () => {
    const fields: FieldDefinition[] = [
      {
        field_id: 'inventory',
        display_name: 'Inventory',
        data_type: 'object',
        required: false,
        constraints: {},
        fields: [{
          field_id: 'ledger_code',
          display_name: 'Ledger code',
          data_type: 'string',
          required: true,
          constraints: {},
        }],
      },
      {
        field_id: 'household_members',
        display_name: 'Household members',
        data_type: 'list',
        required: false,
        constraints: {},
        items: {
          field_id: 'member',
          display_name: 'Member',
          data_type: 'object',
          required: false,
          constraints: {},
          fields: [{
            field_id: 'occupation_label',
            display_name: 'Occupation',
            data_type: 'string',
            required: false,
            constraints: {},
          }],
        },
      },
    ]

    expect(schemaColumns(fields)).toEqual([
      { field_path: 'inventory.ledger_code', label: 'Ledger code', data_type: 'string', required: true },
      { field_path: 'household_members[].occupation_label', label: 'Occupation', data_type: 'string', required: false },
    ])
  })
})
