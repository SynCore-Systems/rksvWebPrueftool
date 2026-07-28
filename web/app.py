from flask import Flask, render_template, request, jsonify, send_file
import os
import re
import subprocess
import shutil
import uuid
import logging
import traceback
import sys
import json
import threading
from datetime import datetime
from itertools import islice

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

UUID_RE = re.compile(r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$')

app.config['MAX_CONTENT_LENGTH'] = MAX_UPLOAD_SIZE

os.makedirs(DATA_FOLDER, exist_ok=True)
os.makedirs(TOOLS_FOLDER, exist_ok=True)

logger.info(f"Data folder: {DATA_FOLDER}")
logger.info(f"Tools folder: {TOOLS_FOLDER}")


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


def save_crypto_material(crypto_path):
    if 'cryptoFile' in request.files and request.files['cryptoFile'].filename != '':
        request.files['cryptoFile'].save(crypto_path)
        logger.info("Crypto file uploaded")
        return True
    if 'cryptoData' in request.form:
        crypto_data = json.loads(request.form['cryptoData'])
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


def extract_reason(output_text):
    """Pull the first human-readable 'verificationResultDetailedMessage' from the
    tool output (the BMF tools put a plain-language summary there for both pass
    and fail). Returns '' if none is found."""
    m = re.search(r'"verificationResultDetailedMessage"\s*:\s*("(?:[^"\\]|\\.)*")', output_text)
    if not m:
        return ''
    try:
        return json.loads(m.group(1))
    except ValueError:
        return ''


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
    results = re.findall(r'validation # \d+:\s*(PASS|FAIL)', output_text)
    results += re.findall(r'"verificationState"\s*:\s*"(PASS|FAIL)"', output_text)
    if not results:
        return 'unknown'
    if 'FAIL' in results:
        return 'fail'
    return 'pass'


def run_verification(jar_path, input_path, crypto_path, job_id, job_dir, output_dir, job_type, input_filename, timezone=DEFAULT_TIMEZONE):
    cmd = ['java', '-Xmx2g', f'-Duser.timezone={timezone}', '-jar', jar_path, '-v', '-f',
           '-i', input_path, '-c', crypto_path, '-o', output_dir]
    logger.info(f"Running: {' '.join(cmd)}")

    with VERIFICATION_SEMAPHORE:
        result = subprocess.run(cmd, cwd=job_dir, capture_output=True, text=True, timeout=300)
    output_text = result.stdout or ""
    if result.stderr:
        output_text += '\n[STDERR]\n' + result.stderr

    logger.info(f"Exit code: {result.returncode}, output: {len(output_text)} chars")

    log_path = os.path.join(output_dir, 'verification.log')
    with open(log_path, 'w', encoding='utf-8') as f:
        f.write(output_text)

    lines = output_text.splitlines()
    verdict = determine_verdict(output_text, result.returncode)
    reason = extract_reason(output_text)
    logger.info(f"Verdict: {verdict}")
    meta = {
        'jobId': job_id,
        'timestamp': datetime.now().isoformat(),
        'type': job_type,
        'inputFile': input_filename,
        'exitCode': result.returncode,
        'verdict': verdict,
        'reason': reason,
        'timezone': timezone,
        'lines': len(lines),
        'chars': len(output_text)
    }
    with open(os.path.join(job_dir, 'meta.json'), 'w') as f:
        json.dump(meta, f)

    preview = '\n'.join(lines[:100])

    return jsonify({
        'jobId': job_id,
        'exitCode': result.returncode,
        'success': result.returncode == 0,
        'verdict': verdict,
        'reason': reason,
        'timezone': timezone,
        'lines': len(lines),
        'chars': len(output_text),
        'preview': preview,
        'logUrl': f'/api/log/{job_id}',
        'downloadUrl': f'/api/download/{job_id}'
    }), 200


@app.route('/api/verify/dep', methods=['POST'])
def verify_dep():
    logger.info("POST /api/verify/dep")
    try:
        if 'depFile' not in request.files or request.files['depFile'].filename == '':
            return jsonify({'error': 'Missing DEP file'}), 400

        if not os.path.exists(DEP_JAR):
            return jsonify({'error': 'DEP verification JAR not found'}), 500

        dep_file = request.files['depFile']
        job_id = str(uuid.uuid4())
        job_dir = os.path.join(DATA_FOLDER, job_id)
        output_dir = os.path.join(job_dir, 'output')
        os.makedirs(output_dir, exist_ok=True)

        dep_path = os.path.join(job_dir, 'dep-export.json')
        crypto_path = os.path.join(job_dir, 'cryptographicMaterialContainer.json')

        dep_file.save(dep_path)

        if not save_crypto_material(crypto_path):
            shutil.rmtree(job_dir)
            return jsonify({'error': 'Missing crypto file or data'}), 400

        timezone = normalize_timezone(request.form.get('timezone', DEFAULT_TIMEZONE))
        return run_verification(DEP_JAR, dep_path, crypto_path,
                                job_id, job_dir, output_dir, 'dep', dep_file.filename, timezone)

    except json.JSONDecodeError:
        return jsonify({'error': 'Invalid crypto JSON data'}), 400
    except subprocess.TimeoutExpired:
        return jsonify({'error': 'Verification timed out (300s)'}), 408
    except Exception as e:
        logger.error(f"Error: {e}\n{traceback.format_exc()}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/verify/receipts', methods=['POST'])
def verify_receipts():
    logger.info("POST /api/verify/receipts")
    try:
        job_id = str(uuid.uuid4())
        job_dir = os.path.join(DATA_FOLDER, job_id)
        output_dir = os.path.join(job_dir, 'output')
        os.makedirs(output_dir, exist_ok=True)

        qr_path = os.path.join(job_dir, 'qr-code-rep.json')
        crypto_path = os.path.join(job_dir, 'cryptographicMaterialContainer.json')

        qr_filename = 'manual-input'
        if 'qrFile' in request.files and request.files['qrFile'].filename != '':
            qr_file = request.files['qrFile']
            qr_file.save(qr_path)
            qr_filename = qr_file.filename
        elif request.form.get('qrString', '').strip():
            with open(qr_path, 'w') as f:
                json.dump([request.form['qrString'].strip()], f)
        else:
            shutil.rmtree(job_dir)
            return jsonify({'error': 'Missing QR file or string'}), 400

        if not save_crypto_material(crypto_path):
            shutil.rmtree(job_dir)
            return jsonify({'error': 'Missing crypto file or data'}), 400

        if not os.path.exists(RECEIPTS_JAR):
            return jsonify({'error': 'Receipts verification JAR not found'}), 500

        timezone = normalize_timezone(request.form.get('timezone', DEFAULT_TIMEZONE))
        return run_verification(RECEIPTS_JAR, qr_path, crypto_path,
                                job_id, job_dir, output_dir, 'receipts', qr_filename, timezone)

    except json.JSONDecodeError:
        return jsonify({'error': 'Invalid crypto JSON data'}), 400
    except subprocess.TimeoutExpired:
        return jsonify({'error': 'Verification timed out (300s)'}), 408
    except Exception as e:
        logger.error(f"Error: {e}\n{traceback.format_exc()}")
        return jsonify({'error': str(e)}), 500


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
        limit = min(int(request.args.get('limit', 1000)), 5000)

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

        zip_path = os.path.join(DATA_FOLDER, f'{job_id}-results')
        zip_file = f'{zip_path}.zip'

        if not os.path.exists(zip_file):
            shutil.make_archive(zip_path, 'zip', DATA_FOLDER, job_id)

        if os.path.exists(zip_file):
            return send_file(zip_file, mimetype='application/zip', as_attachment=True,
                             download_name=f'results-{job_id}.zip')

        return jsonify({'error': 'Archive creation failed'}), 500
    except Exception as e:
        logger.error(f"Error: {e}\n{traceback.format_exc()}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/jobs')
def list_jobs():
    try:
        jobs = []
        for item in os.listdir(DATA_FOLDER):
            meta_path = os.path.join(DATA_FOLDER, item, 'meta.json')
            if os.path.isfile(meta_path):
                try:
                    with open(meta_path, 'r') as f:
                        jobs.append(json.load(f))
                except (json.JSONDecodeError, OSError) as e:
                    logger.warning(f"Skipping corrupt meta.json in {item}: {e}")

        jobs.sort(key=lambda x: x.get('timestamp', ''), reverse=True)
        return jsonify({'jobs': jobs}), 200
    except Exception as e:
        logger.error(f"Error: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/cleanup', methods=['POST'])
def cleanup():
    logger.info("POST /api/cleanup")
    try:
        for item in os.listdir(DATA_FOLDER):
            item_path = os.path.join(DATA_FOLDER, item)
            try:
                if os.path.isdir(item_path):
                    shutil.rmtree(item_path)
                elif os.path.isfile(item_path):
                    os.remove(item_path)
            except Exception as e:
                logger.warning(f"Failed to delete {item_path}: {e}")

        return jsonify({'status': 'ok', 'message': 'All data deleted'}), 200
    except Exception as e:
        logger.error(f"Error: {e}")
        return jsonify({'error': str(e)}), 500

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
    serve(app, host='0.0.0.0', port=8080, threads=8)

