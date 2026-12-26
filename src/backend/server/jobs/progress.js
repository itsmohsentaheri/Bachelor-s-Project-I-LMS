const jobs = new Map();
const runningProcessors = new Map();

function pauseProcessor(id) {
  const processor = runningProcessors.get(id);
  if (!processor || processor.pausing) return false;
  processor.pausing = true;
  processor.child.kill();
  return true;
}
const maxJobHistory = 30;

function updateJob(id, update) {
  if (!id) return;
  const previous = jobs.get(id) || {};
  const now = Date.now();
  const stageStartedAt = update.stage && update.stage !== previous.stage
    ? now
    : previous.stageStartedAt || now;
  // Keep a short activity trail so the UI can show more than the latest line.
  // Consecutive duplicates are skipped to keep the log readable.
  const history = Array.isArray(previous.history) ? previous.history.slice() : [];
  const message = typeof update.message === 'string' ? update.message.trim() : '';
  // Byte-level upload updates have no stage and would flood the log; only
  // record staged progress plus terminal outcomes.
  const recordable = Boolean(update.stage) || update.status === 'failed' || update.status === 'complete';
  if (message && recordable) {
    const last = history[history.length - 1];
    const stage = update.stage || previous.stage || '';
    if (!last || last.message !== message || last.stage !== stage) {
      history.push({
        stage,
        percent: Math.round(Number(update.percent ?? previous.percent) || 0),
        message,
        at: now
      });
      if (history.length > maxJobHistory) history.splice(0, history.length - maxJobHistory);
    }
  }
  jobs.set(id, { ...previous, ...update, history, stageStartedAt, updatedAt: now });
}

module.exports = { jobs, runningProcessors, updateJob, pauseProcessor };
