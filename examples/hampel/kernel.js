'use strict';

function pythonKernelWorker() {
  self.onmessage = async ({data: files, ports: [report]}) => {
    self.onmessage = null;
    const indexURL = 'https://offline.invalid/';

    // The worker inherits the page's network policy. Pyodide can read its bundled files here.
    self.fetch = async (input) => {
      const {href, pathname} = new URL(input instanceof Request ? input.url : input, indexURL);
      const name = pathname.slice(1);
      if (href !== indexURL + name || !Object.hasOwn(files, name)) {
        throw new Error('Only bundled Python runtime files are available offline');
      }
      const response = new Response(files[name]);
      if (!name.endsWith('.wasm')) return response;
      const body = response.body.pipeThrough(new DecompressionStream('gzip'));
      return new Response(body, {headers: {'Content-Type': 'application/wasm'}});
    };

    const output = new Uint8Array(32_000);
    const decoder = new TextDecoder();
    let outputSize = 0;
    let truncated = false;

    function writeOutput(buffer) {
      const length = Math.min(buffer.length, output.length - outputSize);
      output.set(buffer.subarray(0, length), outputSize);
      outputSize += length;
      truncated ||= length < buffer.length;
      return buffer.length;
    }

    function readOutput() {
      const text = decoder.decode(output.subarray(0, outputSize));
      return truncated ? text + '\n[Output truncated]\n' : text;
    }

    function errorText(error) {
      return String(error?.message || error).slice(-8_192);
    }

    try {
      if (typeof DecompressionStream === 'undefined') throw Error('A browser with DecompressionStream support is required.');
      const py = await loadPyodide({indexURL, env: {PYTHONUNBUFFERED: '1'}});
      for (const name of Object.keys(files)) delete files[name];
      py.setStdout({write: writeOutput});
      py.setStderr({write: writeOutput});

      const globals = py.toPy({});
      let cellNumber = 0;
      const execute = py.runPython(`
from json import JSONEncoder
from linecache import cache

from pyodide.code import eval_code


def ExecuteCell(source, namespace, number, reset):
    """Run one cell and return a bounded strict JSON result."""

    if reset:
        namespace.clear()

    namespace["result"] = None
    cache.pop(f"notebook-cell-{number - 24}.py", None)
    eval_code(source, namespace, return_mode="none", filename=f"notebook-cell-{number}.py")

    chunks = []
    size = 0

    for chunk in JSONEncoder(allow_nan=False).iterencode(namespace.get("result")):
        size += len(chunk)

        if size > 256_000:
            raise ValueError("Cell result exceeds the 256,000-character limit")

        chunks.append(chunk)

    return "".join(chunks)


ExecuteCell
`);

      // The private port keeps notebook-generated worker messages away from the UI.
      report.onmessage = ({data: {code, reset}}) => {
        outputSize = 0;
        truncated = false;

        try {
          const value = JSON.parse(execute(code, globals, ++cellNumber, reset));
          report.postMessage({kind: 'result', out: readOutput(), value});
        } catch (error) {
          report.postMessage({kind: 'cell-error', message: errorText(error), out: readOutput()});
        }
      };

      report.postMessage({kind: 'ready'});
    } catch (error) {
      report.postMessage({kind: 'startup-error', message: errorText(error)});
    }
  };
}

class PythonKernel {
  #session = null;
  #pending = null;

  async run(code, reset = false) {
    if (typeof code !== 'string') throw new TypeError('Expected Python source text');
    if (this.#pending) throw new Error('Python is already running a cell');

    return new Promise((resolve, reject) => {
      this.#pending = {payload: {code, reset}, resolve, reject, timer: null};

      try {
        if (this.#session) {
          this.#send();
        } else {
          this.#setTimeout(45_000, 'Python did not start within 45 seconds');
          this.#start();
        }
      } catch (error) {
        this.#terminate(error);
      }
    });
  }

  stop() {
    this.#terminate(new Error('Python execution stopped'));
  }

  #start() {
    const runtime = JSON.parse(document.getElementById('runtime').textContent);

    function decode(name) {
      if (typeof runtime[name] !== 'string' || !runtime[name]) {
        throw new Error(`Missing bundled Python runtime file: ${name}`);
      }
      const binary = atob(runtime[name]);
      const bytes = new Uint8Array(binary.length);
      for (let i = 0; i < bytes.length; i++) bytes[i] = binary.charCodeAt(i);
      return bytes;
    }

    const files = Object.fromEntries(
      ['pyodide.asm.wasm', 'pyodide-lock.json', 'python_stdlib.zip'].map(name => [name, decode(name).buffer]),
    );
    const script = new Blob([
      decode('pyodide.js'), '\n', decode('pyodide.asm.js'), '\n;(', pythonKernelWorker.toString(), ')();\n',
    ], {type: 'text/javascript'});
    const channel = new MessageChannel();
    const url = URL.createObjectURL(script);
    let worker;

    try {
      worker = new Worker(url);
    } catch (error) {
      channel.port1.close();
      channel.port2.close();
      URL.revokeObjectURL(url);
      throw error;
    }

    const session = {worker, port: channel.port1, url};
    this.#session = session;

    session.port.onmessage = ({data}) => this.#receive(session, data);
    session.port.onmessageerror = () => this.#workerError(session, 'Invalid Python worker response');
    worker.onerror = (error) => {
      error.preventDefault();
      this.#workerError(session, error.message || 'Python worker failed');
    };
    worker.postMessage(files, [channel.port2, ...Object.values(files)]);
  }

  #receive(session, data) {
    if (this.#session !== session || !this.#pending) return;

    if (data.kind === 'ready') {
      URL.revokeObjectURL(session.url);
      session.url = null;
      this.#send();
    } else if (data.kind === 'result') {
      this.#settle('resolve', {out: data.out, value: data.value});
    } else if (data.kind === 'cell-error') {
      const error = new Error(data.message);
      error.out = data.out;
      this.#settle('reject', error);
    } else {
      this.#workerError(session, data.message || 'Python worker failed');
    }
  }

  #send() {
    this.#setTimeout(15_000, 'Python execution timed out after 15 seconds');
    this.#session.port.postMessage(this.#pending.payload);
  }

  #setTimeout(delay, message) {
    clearTimeout(this.#pending.timer);
    this.#pending.timer = setTimeout(() => this.#terminate(new Error(message)), delay);
  }

  #workerError(session, message) {
    if (this.#session === session) this.#terminate(new Error(message));
  }

  #settle(action, value) {
    const pending = this.#pending;
    if (!pending) return;
    this.#pending = null;
    clearTimeout(pending.timer);
    pending[action](value);
  }

  #terminate(error) {
    const session = this.#session;
    this.#session = null;

    if (session) {
      session.port.close();
      session.worker.terminate();
      if (session.url) URL.revokeObjectURL(session.url);
    }

    this.#settle('reject', error);
  }
}
