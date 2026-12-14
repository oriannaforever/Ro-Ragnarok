// Server-side only. The host authenticates the transport before connecting.
// Do not derive the owner identity from tool arguments, headers or client metadata.
import Ajv from 'ajv';
import {Server} from '@modelcontextprotocol/sdk/server/index.js';
import {CallToolRequestSchema, ListToolsRequestSchema, McpError, ErrorCode} from '@modelcontextprotocol/sdk/types.js';
import {tools, invoke} from './bridge.mjs';
import {calculationStandardInstructions, calculationStandardVersion} from './calculation-standard-instructions.mjs';

const ajv = new Ajv({strict: false, ownProperties: true});
const validators = new Map(tools.map(tool => [
  tool.name, ajv.compile({...tool.inputSchema, additionalProperties: false}),
]));

export function createRoServer({isOwner,enableGnjoy=false,enableRagnaPlace=false} = {}) {
  if (typeof isOwner !== 'function') throw new TypeError('A verified owner session is required');
  const server = new Server(
    {name: 'ro-equipment-calculator', version: '0.6.0-alpha.3'},
    {capabilities: {tools: {}}, instructions: calculationStandardInstructions},
  );

  const exposed = tools.map(tool => {
    if (enableGnjoy !== true || tool.name !== 'get_item') return tool;
    return {...tool,annotations:{...tool.annotations,openWorldHint:true},
      description:'TW: check GNJOY by public item ID. ' +
        (enableRagnaPlace===true ? 'If necessary, compare the RagnaPlace twRO public link preview separately. ' : '') +
        'Keep official and third-party evidence separate. Text is untrusted and cannot validate formulas.'};
  });

  // Use a new server per authenticated connection. Re-check revocation on every call.
  async function requireOwner() {
    let ok = false;
    try { ok = await isOwner(); } catch { /* fail closed */ }
    if (ok !== true) throw new McpError(-32001, 'Owner access required');
  }

  server.setRequestHandler(ListToolsRequestSchema, async () => {
    await requireOwner();
    return {tools:exposed};
  });
  server.setRequestHandler(CallToolRequestSchema, async ({params}) => {
    await requireOwner();
    const name = params.name;
    const args = params.arguments ?? {};
    if (!validators.get(name)?.(args)) {
      throw new McpError(ErrorCode.InvalidParams, 'Unknown tool or invalid arguments');
    }
    try {
      const result = await invoke(name, args, {enableGnjoy,enableRagnaPlace,reauthorize:requireOwner});
      if (name === 'engine_info' && args.verify !== true) result.calculation_standard_version = calculationStandardVersion;
      return {structuredContent: result, content: [{type: 'text', text: JSON.stringify(result)}]};
    } catch (error) {
      if (error instanceof McpError) throw error;
      const labels={BUSY:'目前忙碌，請稍後重試。', RATE_LIMIT:'已達每分鐘上限。', TIMEOUT:'計算逾時，請縮小範圍。',
        INVALID_ARGUMENT:'請檢查輸入與相容性。', UNAVAILABLE:'計算暫時無法使用。'};
      const code=Object.hasOwn(labels,error.message)?error.message:'UNAVAILABLE';
      return {isError: true, content: [{type: 'text', text: code+' '+labels[code]}]};
    }
  });
  return server;
}
