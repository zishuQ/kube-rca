**`Since`**

0.2.0

## Hierarchy

- [`RawExecResult`](https://docs.docker.com/reference/api/extensions-sdk/ExecResult/RawExecResult/)

  ↳ **`ExecResult`**

## Methods

### lines

▸ **lines**(): `string`[]

Split output lines.

#### Returns

`string`[]

The list of lines.

___

### parseJsonLines

▸ **parseJsonLines**(): `any`[]

Parse each output line as a JSON object.

#### Returns

`any`[]

The list of lines where each line is a JSON object.

___

### parseJsonObject

▸ **parseJsonObject**(): `any`

Parse a well-formed JSON output.

#### Returns

`any`

The JSON object.

## Properties

### cmd

• `Optional` `Readonly` **cmd**: `string`

#### Inherited from

[RawExecResult](https://docs.docker.com/reference/api/extensions-sdk/ExecResult/RawExecResult/).[cmd](https://docs.docker.com/reference/api/extensions-sdk/ExecResult/RawExecResult/#cmd)

___

### killed

• `Optional` `Readonly` **killed**: `boolean`

#### Inherited from

[RawExecResult](https://docs.docker.com/reference/api/extensions-sdk/ExecResult/RawExecResult/).[killed](https://docs.docker.com/reference/api/extensions-sdk/ExecResult/RawExecResult/#killed)

___

### signal

• `Optional` `Readonly` **signal**: `string`

#### Inherited from

[RawExecResult](https://docs.docker.com/reference/api/extensions-sdk/ExecResult/RawExecResult/).[signal](https://docs.docker.com/reference/api/extensions-sdk/ExecResult/RawExecResult/#signal)

___

### code

• `Optional` `Readonly` **code**: `number`

#### Inherited from

[RawExecResult](https://docs.docker.com/reference/api/extensions-sdk/ExecResult/RawExecResult/).[code](https://docs.docker.com/reference/api/extensions-sdk/ExecResult/RawExecResult/#code)

___

### stdout

• `Readonly` **stdout**: `string`

#### Inherited from

[RawExecResult](https://docs.docker.com/reference/api/extensions-sdk/ExecResult/RawExecResult/).[stdout](https://docs.docker.com/reference/api/extensions-sdk/ExecResult/RawExecResult/#stdout)

___

### stderr

• `Readonly` **stderr**: `string`

#### Inherited from

[RawExecResult](https://docs.docker.com/reference/api/extensions-sdk/ExecResult/RawExecResult/).[stderr](https://docs.docker.com/reference/api/extensions-sdk/ExecResult/RawExecResult/#stderr)
