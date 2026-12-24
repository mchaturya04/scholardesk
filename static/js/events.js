/** Read one JSON object per line from a response body, however the network splits it. */
export async function* readEvents(body) {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let waiting = '';
  try {
    while (true) {
      const {value, done} = await reader.read();
      waiting += done ? decoder.decode() : decoder.decode(value, {stream: true});
      const lines = waiting.split('\n');
      waiting = done ? '' : lines.pop();
      for (const line of lines) if (line.trim()) yield JSON.parse(line);
      if (done) return;
    }
  } finally {
    reader.cancel().catch(() => {});
  }
}
