"""Read CommonJS prompt packs using the Node runtime, without Python JS deps."""
import json
import shutil
import subprocess
from pathlib import Path

RUNNER = "process.stdout.write(JSON.stringify(require(process.argv[1])))"


def read(path):
	path = Path(path).resolve()
	exe = shutil.which('node')
	if not exe:
		raise SystemExit('--prompts *.js needs Node on PATH; export JSON with '
			'music-tree/tools/export-generation-prompts.cjs instead')
	try:
		result = subprocess.run([exe, '-e', RUNNER, str(path)], capture_output=True,
			text=True, encoding='utf-8', check=True)
	except subprocess.CalledProcessError as err:
		detail = err.stderr.strip()
		raise SystemExit(f'{path}: node could not read the prompt file' +
			(f'\n{detail}' if detail else ''))
	try:
		return json.loads(result.stdout)
	except (ValueError, TypeError) as err:
		raise SystemExit(f'{path}: prompt file did not return JSON ({err})')
