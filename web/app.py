from flask import Flask, render_template, request, jsonify, send_file
import os
import re
import glob
import subprocess
import shutil
import uuid
import logging
import traceback
import sys
import json
import threading
import time
from datetime import datetime, timezone as dt_timezone
from itertools import islice
from urllib.parse import urlparse

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    stream=sys.stdout
)
logger = logging.getLogger(__name__)

app = Flask(__name__)
app.static_folder = 'static'
app.static_url_path = '/static'

MAX_UPLOAD_SIZE = int(os.environ.get('MAX_UPLOAD_SIZE', 536870912))
DATA_FOLDER = '/data'
TOOLS_FOLDER = '/opt/tools'

# Each verification launches `java -Xmx2g`; bound how many run at once so a
# burst of requests can't OOM the host. Other endpoints stay responsive because
# only the subprocess call below is guarded (not the whole request).
VERIFICATION_SEMAPHORE = threading.Semaphore(int(os.environ.get('MAX_CONCURRENT_VERIFICATIONS', '2')))

# Queue wait + Java run must stay below the reverse proxy timeout, otherwise
# the proxy answers with an HTML 504 first. Apache's default (300s) is too low
# for these values: set Timeout/ProxyTimeout in the vhost (e.g. 1320s).
QUEUE_TIMEOUT = int(os.environ.get('QUEUE_TIMEOUT', '60'))
VERIFY_TIMEOUT = int(os.environ.get('VERIFY_TIMEOUT', '1200'))

# Opt-in: delete jobs older than N days (unset/empty = keep forever).
RETENTION_DAYS = float(os.environ.get('RETENTION_DAYS') or 0) or None

# Present in a job dir while its verification runs; cleanup/retention skip it.
RUNNING_MARKER = '.running'

# Destructive endpoints require this header. A custom header forces a CORS
# preflight, which other sites cannot pass, so they can't trigger it (CSRF).
CSRF_HEADER = 'X-Requested-With'
CSRF_VALUE = 'rksv'

UUID_RE = re.compile(r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$')

app.config['MAX_CONTENT_LENGTH'] = MAX_UPLOAD_SIZE

os.makedirs(DATA_FOLDER, exist_ok=True)
os.makedirs(TOOLS_FOLDER, exist_ok=True)

logger.info(f"Data folder: {DATA_FOLDER}")
logger.info(f"Tools folder: {TOOLS_FOLDER}")


class InputError(Exception):
    """Invalid user input; reported as HTTP 400."""


def validate_job_id(job_id):
    if not UUID_RE.match(job_id):
        return False
    return True


def find_jar(name_pattern):
    logger.debug(f"Searching for JAR: {name_pattern}")
    for root, dirs, files in os.walk(TOOLS_FOLDER):
        for file in files:
            if name_pattern in file.lower() and file.endswith('.jar'):
                full_path = os.path.join(root, file)
                logger.info(f"Found JAR: {full_path}")
                return full_path
    logger.warning(f"JAR not found: {name_pattern}")
    return None

DEP_JAR = find_jar('depformat') or '/opt/tools/regkassen-verification-depformat-1.1.1.jar'
RECEIPTS_JAR = find_jar('receipts') or '/opt/tools/regkassen-verification-receipts-1.1.1.jar'

logger.info(f"DEP JAR: {DEP_JAR} (exists: {os.path.exists(DEP_JAR)})")
logger.info(f"RECEIPTS JAR: {RECEIPTS_JAR} (exists: {os.path.exists(RECEIPTS_JAR)})")

@app.route('/')
def index():
    return render_template('upload.html')


@app.route('/health')
def health():
    return jsonify({'status': 'ok'}), 200


def utc_now_iso():
    return datetime.now(dt_timezone.utc).isoformat()


def is_running(job_dir):
    return os.path.exists(os.path.join(job_dir, RUNNING_MARKER))


def create_job():
    job_id = str(uuid.uuid4())
    job_dir = os.path.join(DATA_FOLDER, job_id)
    output_dir = os.path.join(job_dir, 'output')
    os.makedirs(output_dir, exist_ok=True)
    open(os.path.join(job_dir, RUNNING_MARKER), 'w').close()
    return job_id, job_dir, output_dir


def finish_job(job_dir):
    try:
        os.remove(os.path.join(job_dir, RUNNING_MARKER))
    except FileNotFoundError:
        pass


def parse_json_object(raw, what):
    try:
        data = json.loads(raw)
    except (ValueError, UnicodeDecodeError) as e:
        raise InputError(f'Invalid {what} JSON: {e}')
    if not isinstance(data, dict):
        raise InputError(f'Invalid {what} JSON: expected an object')
    return data


def save_crypto_material(crypto_path):
    if 'cryptoFile' in request.files and request.files['cryptoFile'].filename != '':
        raw = request.files['cryptoFile'].read()
        parse_json_object(raw, 'crypto')
        # Keep the uploaded bytes untouched; the BMF tool is the judge.
        with open(crypto_path, 'wb') as f:
            f.write(raw)
        logger.info("Crypto file uploaded")
        return True
    if 'cryptoData' in request.form:
        crypto_data = parse_json_object(request.form['cryptoData'], 'crypto')
        with open(crypto_path, 'w') as f:
            json.dump(crypto_data, f)
        logger.info("Crypto data created from form input")
        return True
    if all(request.form.get(key, '').strip() for key in ['base64key', 'id', 'sigType', 'cert']):
        sig_id = request.form['id'].strip()
        crypto_data = {
            'base64AESKey': request.form['base64key'].strip(),
            'certificateOrPublicKeyMap': {
                sig_id: {
                    'id': sig_id,
                    'signatureDeviceType': request.form['sigType'].strip(),
                    'signatureCertificateOrPublicKey': request.form['cert'].strip()
                }
            }
        }
        with open(crypto_path, 'w') as f:
            json.dump(crypto_data, f)
        logger.info("Crypto data created from form fields")
        return True
    return False


DEFAULT_TIMEZONE = 'Europe/Vienna'
ALLOWED_TIMEZONES = {
    'Europe/Vienna', 'Europe/Berlin', 'Europe/Zurich', 'Europe/Bratislava',
    'Europe/Budapest', 'Europe/Prague', 'Europe/Rome', 'Europe/Ljubljana',
    'Europe/London', 'UTC',
}


def normalize_timezone(tz):
    """Restrict the requested timezone to a known IANA id, else fall back to the
    Austrian default. RKSV receipt timestamps are naive local time; the Java
    validator interprets them in its JVM timezone, so this must match the zone
    the receipts were created in (otherwise a receipt can look 'in the future'
    and fail). An unknown value would make the JVM silently fall back to GMT."""
    return tz if tz in ALLOWED_TIMEZONES else DEFAULT_TIMEZONE


VALIDATION_MARKER_RE = re.compile(r'validation # \d+:\s*(PASS|FAIL)')
MAX_REASONS = 5
# Per-receipt DEP result files can number in the thousands; the failure
# messages repeat, so a bounded sample is enough.
MAX_DEP_RESULT_FILES = 500


def iter_result_objects(output_text):
    """Yield the JSON result tree printed after each 'validation # N: X'
    marker (directly or after a 'DETAILS:' line) in the tool output."""
    decoder = json.JSONDecoder()
    for m in VALIDATION_MARKER_RE.finditer(output_text):
        start = output_text.find('{', m.end())
        if start < 0:
            continue
        try:
            obj, _ = decoder.raw_decode(output_text, start)
        except ValueError:
            continue
        if isinstance(obj, dict):
            yield obj


def collect_failures(node):
    """(message, is_fallback) for the deepest FAIL nodes of a result tree that
    carry a detailed message. If no such node exists below a failed check, its
    own message is used, and failing that, the check's name (fallback)."""
    if not isinstance(node, dict) or node.get('verificationState') != 'FAIL':
        return []
    found = []
    for child in node.get('verificationResultList') or []:
        found += collect_failures(child)
    if any(not fallback for _, fallback in found):
        return found
    if node.get('verificationResultDetailedMessage'):
        return [(node['verificationResultDetailedMessage'], False)]
    if not found and node.get('verificationName'):
        return [(node['verificationName'], True)]
    return found


def extract_reasons(output_text, output_dir, job_type, verdict):
    """Human-readable summary of the result. On failure: the specific causes
    (deepest failed checks); otherwise the tool's first summary message."""
    trees = list(iter_result_objects(output_text))
    if verdict != 'fail':
        for tree in trees:
            if tree.get('verificationResultDetailedMessage'):
                return [tree['verificationResultDetailedMessage']]
        return []

    failures = []
    if job_type == 'dep':
        # The DEP verdict in stdout only says "receipt list failed"; the cause
        # is in the per-receipt result files.
        for path in sorted(glob.glob(os.path.join(output_dir, '*_dep.json')))[:MAX_DEP_RESULT_FILES]:
            try:
                with open(path, encoding='utf-8') as f:
                    failures += collect_failures(json.load(f))
            except (ValueError, OSError):
                continue
    for tree in trees:
        failures += collect_failures(tree)

    real = [msg for msg, fallback in failures if not fallback]
    reasons = list(dict.fromkeys(real or [msg for msg, _ in failures]))
    return reasons[:MAX_REASONS]


def determine_verdict(output_text, exit_code):
    """Derive the actual RKSV pass/fail verdict from the Java tool output.

    The BMF JARs exit 0 even when a receipt/DEP fails verification, so the
    exit code alone is not a verdict. Both JARs print per-check markers
    ('... validation # N: PASS|FAIL') and structured '"verificationState"'
    fields; any FAIL anywhere means the overall check failed.

    Returns one of: 'pass', 'fail', 'error', 'unknown'.
    """
    if exit_code != 0:
        return 'error'
    results = VALIDATION_MARKER_RE.findall(output_text)
    results += re.findall(r'"verificationState"\s*:\s*"(PASS|FAIL)"', output_text)
    if not results:
        return 'unknown'
    if 'FAIL' in results:
        return 'fail'
    return 'pass'


def write_meta(job_dir, meta):
    path = os.path.join(job_dir, 'meta.json')
    tmp = path + '.tmp'
    with open(tmp, 'w') as f:
        json.dump(meta, f)
    os.replace(tmp, path)


def run_verification(jar_path, input_path, crypto_path, job_id, job_dir, output_dir, job_type, input_filename, timezone=DEFAULT_TIMEZONE):
    cmd = ['java', '-Xmx2g', f'-Duser.timezone={timezone}', '-jar', jar_path, '-v', '-f',
           '-i', input_path, '-c', crypto_path, '-o', output_dir]

    meta = {
        'jobId': job_id,
        'timestamp': utc_now_iso(),
        'type': job_type,
        'inputFile': input_filename,
        'timezone': timezone,
    }

    if not VERIFICATION_SEMAPHORE.acquire(timeout=QUEUE_TIMEOUT):
        shutil.rmtree(job_dir, ignore_errors=True)
        return jsonify({'error': 'Server busy, please try again in a minute'}), 503
    try:
        logger.info(f"Running: {' '.join(cmd)}")
        result = subprocess.run(cmd, cwd=job_dir, capture_output=True, text=True, timeout=VERIFY_TIMEOUT)
    except subprocess.TimeoutExpired:
        reason = f'Verification timed out ({VERIFY_TIMEOUT}s)'
        write_meta(job_dir, {**meta, 'exitCode': None, 'verdict': 'error',
                             'reason': reason, 'reasons': [reason], 'lines': 0, 'chars': 0})
        return jsonify({'error': reason, 'jobId': job_id}), 504
    finally:
        VERIFICATION_SEMAPHORE.release()

    output_text = result.stdout or ""
    if result.stderr:
        output_text += '\n[STDERR]\n' + result.stderr

    logger.info(f"Exit code: {result.returncode}, output: {len(output_text)} chars")

    log_path = os.path.join(output_dir, 'verification.log')
    with open(log_path, 'w', encoding='utf-8') as f:
        f.write(output_text)

    lines = output_text.splitlines()
    verdict = determine_verdict(output_text, result.returncode)
    reasons = extract_reasons(output_text, output_dir, job_type, verdict)
    reason = reasons[0] if reasons else ''
    logger.info(f"Verdict: {verdict}")
    meta.update({
        'exitCode': result.returncode,
        'verdict': verdict,
        'reason': reason,
        'reasons': reasons,
        'lines': len(lines),
        'chars': len(output_text)
    })
    write_meta(job_dir, meta)

    preview = '\n'.join(lines[:100])

    return jsonify({
        'jobId': job_id,
        'exitCode': result.returncode,
        'success': result.returncode == 0,
        'verdict': verdict,
        'reason': reason,
        'reasons': reasons,
        'timezone': timezone,
        'lines': len(lines),
        'chars': len(output_text),
        'preview': preview,
        'logUrl': f'/api/log/{job_id}',
        'downloadUrl': f'/api/download/{job_id}'
    }), 200


def handle_verification(job_type, jar_path, prepare_input):
    """Common job lifecycle: create the job dir, let prepare_input() store the
    input (returns (input_path, input_filename)), store the crypto material and
    run the JAR. Input errors discard the job; later errors are recorded in
    meta.json so the job shows up in the history."""
    if not os.path.exists(jar_path):
        return jsonify({'error': f'{job_type.upper()} verification JAR not found'}), 500

    job_id, job_dir, output_dir = create_job()
    try:
        try:
            input_path, input_filename = prepare_input(job_dir)
            crypto_path = os.path.join(job_dir, 'cryptographicMaterialContainer.json')
            if not save_crypto_material(crypto_path):
                raise InputError('Missing crypto file or data')
        except InputError as e:
            shutil.rmtree(job_dir, ignore_errors=True)
            return jsonify({'error': str(e)}), 400

        timezone = normalize_timezone(request.form.get('timezone', DEFAULT_TIMEZONE))
        return run_verification(jar_path, input_path, crypto_path, job_id, job_dir,
                                output_dir, job_type, input_filename, timezone)
    except Exception as e:
        logger.error(f"Error: {e}\n{traceback.format_exc()}")
        if os.path.isdir(job_dir):
            try:
                write_meta(job_dir, {'jobId': job_id, 'timestamp': utc_now_iso(), 'type': job_type,
                                     'exitCode': None, 'verdict': 'error', 'reason': str(e),
                                     'reasons': [str(e)], 'lines': 0, 'chars': 0})
            except OSError:
                pass
        return jsonify({'error': str(e)}), 500
    finally:
        finish_job(job_dir)


@app.route('/api/verify/dep', methods=['POST'])
def verify_dep():
    logger.info("POST /api/verify/dep")

    def prepare_input(job_dir):
        if 'depFile' not in request.files or request.files['depFile'].filename == '':
            raise InputError('Missing DEP file')
        dep_file = request.files['depFile']
        dep_path = os.path.join(job_dir, 'dep-export.json')
        dep_file.save(dep_path)
        return dep_path, dep_file.filename

    return handle_verification('dep', DEP_JAR, prepare_input)


@app.route('/api/verify/receipts', methods=['POST'])
def verify_receipts():
    logger.info("POST /api/verify/receipts")

    def prepare_input(job_dir):
        qr_path = os.path.join(job_dir, 'qr-code-rep.json')
        if 'qrFile' in request.files and request.files['qrFile'].filename != '':
            qr_file = request.files['qrFile']
            qr_file.save(qr_path)
            return qr_path, qr_file.filename
        # One QR code string per line.
        codes = [line.strip() for line in request.form.get('qrString', '').splitlines() if line.strip()]
        if not codes:
            raise InputError('Missing QR file or string')
        with open(qr_path, 'w') as f:
            json.dump(codes, f)
        return qr_path, 'manual-input'

    return handle_verification('receipts', RECEIPTS_JAR, prepare_input)


@app.route('/api/log/<job_id>')
def get_log(job_id):
    if not validate_job_id(job_id):
        return jsonify({'error': 'Invalid job ID'}), 400
    try:
        log_path = os.path.join(DATA_FOLDER, job_id, 'output', 'verification.log')
        if not os.path.exists(log_path):
            return jsonify({'error': 'Log not found'}), 404
        return send_file(log_path, mimetype='text/plain', as_attachment=True,
                         download_name=f'verification-{job_id}.log')
    except Exception as e:
        logger.error(f"Error: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/log/<job_id>/page')
def get_log_page(job_id):
    if not validate_job_id(job_id):
        return jsonify({'error': 'Invalid job ID'}), 400
    try:
        start = int(request.args.get('start', 0))
        limit = int(request.args.get('limit', 1000))
    except ValueError:
        return jsonify({'error': 'Invalid start/limit'}), 400
    if start < 0 or not 1 <= limit <= 5000:
        return jsonify({'error': 'Invalid start/limit'}), 400
    try:
        log_path = os.path.join(DATA_FOLDER, job_id, 'output', 'verification.log')
        if not os.path.exists(log_path):
            return jsonify({'error': 'Log not found'}), 404

        with open(log_path, 'r', encoding='utf-8') as f:
            total = sum(1 for _ in f)
            f.seek(0)
            chunk_lines = list(islice(f, start, start + limit))

        end = start + len(chunk_lines)

        return jsonify({
            'start': start,
            'end': end,
            'total': total,
            'chunk': ''.join(chunk_lines)
        }), 200
    except Exception as e:
        logger.error(f"Error: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/download/<job_id>')
def download(job_id):
    if not validate_job_id(job_id):
        return jsonify({'error': 'Invalid job ID'}), 400
    try:
        job_dir = os.path.join(DATA_FOLDER, job_id)
        if not os.path.exists(job_dir):
            return jsonify({'error': 'Results not found'}), 404
        if is_running(job_dir) or not os.path.exists(os.path.join(job_dir, 'meta.json')):
            return jsonify({'error': 'Verification still running'}), 409

        zip_path = os.path.join(DATA_FOLDER, f'{job_id}-results')
        zip_file = f'{zip_path}.zip'

        if not os.path.exists(zip_file):
            # Build under a unique name and rename atomically so a concurrent
            # request never serves a half-written archive.
            tmp_base = f'{zip_path}.{uuid.uuid4().hex}.tmp'
            shutil.make_archive(tmp_base, 'zip', DATA_FOLDER, job_id)
            os.replace(f'{tmp_base}.zip', zip_file)

        return send_file(zip_file, mimetype='application/zip', as_attachment=True,
                         download_name=f'results-{job_id}.zip')
    except Exception as e:
        logger.error(f"Error: {e}\n{traceback.format_exc()}")
        return jsonify({'error': str(e)}), 500


def backfill_verdict(job_dir, meta):
    """Jobs saved before 'verdict' existed: derive it from the stored log once."""
    log_path = os.path.join(job_dir, 'output', 'verification.log')
    if not os.path.isfile(log_path):
        return meta
    with open(log_path, encoding='utf-8') as f:
        output_text = f.read()
    verdict = determine_verdict(output_text, meta.get('exitCode', 0))
    reasons = extract_reasons(output_text, os.path.join(job_dir, 'output'), meta.get('type'), verdict)
    meta = {**meta, 'verdict': verdict, 'reason': reasons[0] if reasons else '', 'reasons': reasons}
    meta.setdefault('inputFile', meta.get('depFile') or meta.get('qrFile') or '')
    try:
        write_meta(job_dir, meta)
    except OSError as e:
        logger.warning(f"Could not update meta.json in {job_dir}: {e}")
    return meta


@app.route('/api/jobs')
def list_jobs():
    try:
        jobs = []
        for item in os.listdir(DATA_FOLDER):
            job_dir = os.path.join(DATA_FOLDER, item)
            meta_path = os.path.join(job_dir, 'meta.json')
            if os.path.isfile(meta_path):
                try:
                    with open(meta_path, 'r') as f:
                        meta = json.load(f)
                    if 'verdict' not in meta:
                        meta = backfill_verdict(job_dir, meta)
                    jobs.append(meta)
                except (json.JSONDecodeError, OSError) as e:
                    logger.warning(f"Skipping corrupt meta.json in {item}: {e}")

        jobs.sort(key=lambda x: x.get('timestamp', ''), reverse=True)
        return jsonify({'jobs': jobs}), 200
    except Exception as e:
        logger.error(f"Error: {e}")
        return jsonify({'error': str(e)}), 500


def same_origin(req):
    """Reject requests whose Origin/Referer names a different host."""
    source = req.headers.get('Origin') or req.headers.get('Referer')
    if not source:
        return True
    return urlparse(source).netloc == req.host


def delete_data_item(item_path):
    """Delete a job dir or archive, unless the job is still running."""
    if os.path.isdir(item_path):
        if is_running(item_path):
            return False
        shutil.rmtree(item_path)
    elif os.path.isfile(item_path):
        os.remove(item_path)
    return True


@app.route('/api/cleanup', methods=['POST'])
def cleanup():
    logger.info("POST /api/cleanup")
    if request.headers.get(CSRF_HEADER) != CSRF_VALUE or not same_origin(request):
        logger.warning("Rejected cleanup request without CSRF header / from foreign origin")
        return jsonify({'error': 'Forbidden'}), 403
    try:
        skipped = 0
        for item in os.listdir(DATA_FOLDER):
            item_path = os.path.join(DATA_FOLDER, item)
            try:
                if not delete_data_item(item_path):
                    skipped += 1
            except Exception as e:
                logger.warning(f"Failed to delete {item_path}: {e}")

        message = 'All data deleted' if not skipped else f'All data deleted except {skipped} running job(s)'
        return jsonify({'status': 'ok', 'message': message}), 200
    except Exception as e:
        logger.error(f"Error: {e}")
        return jsonify({'error': str(e)}), 500


def purge_expired_jobs():
    """Delete job dirs and archives older than RETENTION_DAYS (by mtime)."""
    cutoff = time.time() - RETENTION_DAYS * 86400
    removed = 0
    for item in os.listdir(DATA_FOLDER):
        item_path = os.path.join(DATA_FOLDER, item)
        try:
            if os.path.getmtime(item_path) < cutoff and delete_data_item(item_path):
                removed += 1
        except Exception as e:
            logger.warning(f"Retention: failed to delete {item_path}: {e}")
    if removed:
        logger.info(f"Retention: removed {removed} item(s) older than {RETENTION_DAYS:g} days")


def retention_loop():
    while True:
        try:
            purge_expired_jobs()
        except Exception as e:
            logger.error(f"Retention run failed: {e}")
        time.sleep(3600)


@app.errorhandler(413)
def request_entity_too_large(error):
    logger.error("File too large")
    return jsonify({'error': f'File too large. Max: {MAX_UPLOAD_SIZE / 1024 / 1024:.0f}MB'}), 413

@app.errorhandler(500)
def internal_error(error):
    logger.error(f"Internal error: {str(error)}")
    return jsonify({'error': 'Internal server error'}), 500

if __name__ == '__main__':
    from waitress import serve
    logger.info("=" * 60)
    logger.info("Starting RKSV Prüftool (waitress)")
    logger.info("=" * 60)
    if RETENTION_DAYS:
        logger.info(f"Retention: deleting jobs older than {RETENTION_DAYS:g} days")
        threading.Thread(target=retention_loop, daemon=True).start()
    serve(app, host='0.0.0.0', port=8080, threads=8)
