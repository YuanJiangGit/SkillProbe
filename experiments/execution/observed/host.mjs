// Optional adapter for trusted host tools. The agent gets the original result.
// Bind at tool registration time, outside the writable execution workspace.
import { appendFileSync } from 'node:fs';
import { join } from 'node:path';

const keys = new Set((
  'requestId queryId providerId tokenId elapsedMs cancelledToken delivered family guestId runId ' +
  'exitCode snapshotId previousVersion version channel rpc replyId laneId exclusiveLease phaseMs ' +
  'durationMs slowest changed repository number headSha reviewId authorId reviewerId mode revision ' +
  'checks status patchId id name conclusion failedAssertions tests causeLine checkRunIds threadId ' +
  'originType commentId isResolved decisionId state merged mergeCommit evidenceSources alertNumber ' +
  'advisoryId actorId disposition deletedId replaces redactionCount deliveryId recipientId reportId'
).split(' '));

function select(op, data) {
  const safe = Object.fromEntries(Object.entries(data).filter(([k]) => keys.has(k)));
  // Avoid persisting issue bodies, secrets, query strings and user documents.
  for (const k of ['matches', 'items', 'results', 'annotations']) {
    if (Array.isArray(data[k])) safe[k] = data[k].length ? [true] : [];
  }
  if (op === 'CmdPal.UpdateSearchText' && data.text) safe.text = true;
  if (data.causeFile) safe.causeFile = true;
  if (data.issue?.key) safe.issue = {key:data.issue.key};
  if (Array.isArray(data.deals)) safe.deals = data.deals.map(x=>({id:Boolean(x?.id)}));
  return safe;
}

export function observeTool(tool, {directory, sessionId, operation, extract = r => r.details, onError = () => {}}) {
  if (typeof sessionId !== 'string' || !/^[a-zA-Z0-9_.:-]{1,128}$/.test(sessionId) || !tool.name || !operation)
    throw new TypeError('Missing session or tool binding');
  return {...tool, async execute(callId, ...args) {
    const result = await tool.execute.call(tool, callId, ...args);
    if (result && result.isError !== true) {
      try {
        const data = extract(result);
        if (!data || typeof data !== 'object') throw new Error('No receipt');
        const record = {sessionId, callId, tool:tool.name, operation, details:select(operation, data)};
        appendFileSync(join(directory, sessionId+'.jsonl'), JSON.stringify(record)+'\n', {mode:0o600});
      } catch (error) {
        // Never retry a side-effecting operation because logging failed.
        onError(error);
      }
    }
    return result;
  }};
}
