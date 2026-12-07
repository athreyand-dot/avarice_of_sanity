type Schema = {
  type?: string
  const?: unknown
  enum?: readonly unknown[]
  anyOf?: readonly Schema[]
  $ref?: string
  $defs?: Record<string, Schema>
  items?: Schema
  properties?: Record<string, Schema>
  required?: readonly string[]
  propertyNames?: Schema
  additionalProperties?: boolean | Schema
  pattern?: string
  format?: string
  maxLength?: number
  maxItems?: number
  maxProperties?: number
  minimum?: number
  maximum?: number
  exclusiveMinimum?: number
}

function valid(value: unknown, schema: Schema, root: Schema): boolean {
  if (schema.$ref) {
    const resolved = root.$defs?.[schema.$ref.split('/').at(-1) ?? '']
    return resolved !== undefined && valid(value, resolved, root)
  }
  if (schema.anyOf) return schema.anyOf.some((choice) => valid(value, choice, root))
  if ('const' in schema) return value === schema.const
  if (schema.enum) return schema.enum.includes(value)
  if (schema.type === 'null') return value === null
  if (schema.type === 'boolean') return typeof value === 'boolean'
  if (schema.type === 'string') {
    if (typeof value !== 'string') return false
    if (schema.maxLength !== undefined && [...value].length > schema.maxLength) return false
    if (schema.pattern) {
      const match = new RegExp(schema.pattern, 'u').exec(value)
      if (!match || (schema.pattern.startsWith('^') && schema.pattern.endsWith('$') && match[0] !== value)) return false
    }
    if (schema.format === 'uuid') return /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(value)
    if (schema.format === 'date-time') return /T.+(?:Z|[+-]\d\d:\d\d)$/i.test(value) && Number.isFinite(Date.parse(value))
    return true
  }
  if (schema.type === 'number' || schema.type === 'integer') {
    return typeof value === 'number' && Number.isFinite(value)
      && (schema.type !== 'integer' || Number.isSafeInteger(value))
      && (schema.minimum === undefined || value >= schema.minimum)
      && (schema.maximum === undefined || value <= schema.maximum)
      && (schema.exclusiveMinimum === undefined || value > schema.exclusiveMinimum)
  }
  if (schema.type === 'array') {
    return Array.isArray(value) && (schema.maxItems === undefined || value.length <= schema.maxItems)
      && (schema.items === undefined || value.every((item) => valid(item, schema.items!, root)))
  }
  if (schema.type === 'object') {
    if (typeof value !== 'object' || value === null || Array.isArray(value)) return false
    const prototype = Object.getPrototypeOf(value)
    if (prototype !== Object.prototype && prototype !== null) return false
    const entries = Object.entries(value)
    if (schema.maxProperties !== undefined && entries.length > schema.maxProperties) return false
    if (schema.required?.some((key) => !Object.hasOwn(value, key))) return false
    return entries.every(([key, entry]) => {
      if (schema.propertyNames && !valid(key, schema.propertyNames, root)) return false
      if (schema.properties && Object.hasOwn(schema.properties, key)) {
        return valid(entry, schema.properties[key], root)
      }
      if (typeof schema.additionalProperties === 'object') return valid(entry, schema.additionalProperties, root)
      return schema.additionalProperties !== false
    })
  }
  return schema.type === undefined
}

export function matchesSchema(value: unknown, schema: Schema): boolean {
  return valid(value, schema, schema)
}
