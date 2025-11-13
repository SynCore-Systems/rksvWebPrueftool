from flask import Flask, render_template, request, jsonify, send_file
import os
import subprocess
import shutil
from pathlib import Path
import uuid
import logging
import traceback
import sys
import json
from datetime import datetime

logging.basicConfig(
    level=logging.DEBUG,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    stream=sys.stdout
)
logger = logging.getLogger(__name__)

app = Flask(__name__)
app.static_folder = 'static'
app.static_url_path = '/static'

MAX_UPLOAD_SIZE = int(os.environ.get('MAX_UPLOAD_SIZE', 536870912))
UPLOAD_FOLDER = '/uploads'
DATA_FOLDER = '/data'
TOOLS_FOLDER = '/opt/tools'


app.config['MAX_CONTENT_LENGTH'] = MAX_UPLOAD_SIZE
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(DATA_FOLDER, exist_ok=True)
os.makedirs(TOOLS_FOLDER, exist_ok=True)

logger.info(f"Upload folder: {UPLOAD_FOLDER}")
logger.info(f"Data folder: {DATA_FOLDER}")
logger.info(f"Tools folder: {TOOLS_FOLDER}")

def find_jar(name_pattern):
    logger.debug(f"Searching for JAR: {name_pattern}")
    for root, dirs, files in os.walk(TOOLS_FOLDER):
        logger.debug(f"Scanning: {root}")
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

if os.path.exists(TOOLS_FOLDER):
    logger.info(f"Tools folder contents: {os.listdir(TOOLS_FOLDER)}")

@app.route('/')
def index():
    logger.debug("GET /")
    return render_template('upload.html')

@app.route('/health')
def health():
    logger.debug("GET /health")
    return jsonify({'status': 'ok'}), 200

@app.route('/api/verify/dep', methods=['POST'])
def verify_dep():
    logger.info("POST /api/verify/dep")
    try:
        if 'depFile' not in request.files:
            logger.error("Missing depFile")
            return jsonify({'error': 'Missing depFile'}), 400

        dep_file = request.files['depFile']
        logger.info(f"File: {dep_file.filename}")

        if dep_file.filename == '':
            logger.error("Empty filename")
            return jsonify({'error': 'No file selected'}), 400

        if not os.path.exists(DEP_JAR):
            logger.error(f"DEP JAR not found: {DEP_JAR}")
            return jsonify({'error': f'DEP JAR not found'}), 500

        job_id = str(uuid.uuid4())
        job_dir = os.path.join(DATA_FOLDER, job_id)
        output_dir = os.path.join(job_dir, 'output')
        os.makedirs(output_dir, exist_ok=True)

        dep_path = os.path.join(job_dir, 'dep-export.json')
        crypto_path = os.path.join(job_dir, 'cryptographicMaterialContainer.json')

        dep_file.save(dep_path)

        # Handle crypto file or data
        if 'cryptoFile' in request.files and request.files['cryptoFile'].filename != '':
            crypto_file = request.files['cryptoFile']
            crypto_file.save(crypto_path)
            logger.info("Crypto file uploaded")
        elif 'cryptoData' in request.form:
            try:
                crypto_data = json.loads(request.form.get('cryptoData'))
                with open(crypto_path, 'w') as f:
                    json.dump(crypto_data, f)
                logger.info("Crypto data created from form input")
            except Exception as e:
                logger.error(f"Failed to create crypto from data: {str(e)}")
                return jsonify({'error': 'Invalid crypto data'}), 400
        else:
            logger.error("No crypto file or data provided")
            return jsonify({'error': 'Missing crypto file or data'}), 400

        logger.info(f"Files saved to {job_dir}")

        cmd = ['java', '-Xmx2g', '-jar', DEP_JAR, '-v', '-f']
        cmd.extend(['-i', dep_path, '-c', crypto_path, '-o', output_dir])

        logger.info(f"Command: {' '.join(cmd)}")

        try:
            result = subprocess.run(cmd, cwd=job_dir, capture_output=True, text=True, timeout=300)
            output_text = result.stdout if result.stdout else ""
            if result.stderr:
                output_text += '\n[STDERR]\n' + result.stderr
            
            logger.info(f"Exit code: {result.returncode}")
            logger.info(f"Output length: {len(output_text)} chars")
            
            # Save full log to file
            log_path = os.path.join(output_dir, 'verification.log')
            with open(log_path, 'w', encoding='utf-8') as f:
                f.write(output_text)
            logger.info(f"Log saved to {log_path}")
            
            # Save metadata
            meta_path = os.path.join(job_dir, 'meta.json')
            meta = {
                'jobId': job_id,
                'timestamp': datetime.now().isoformat(),
                'type': 'dep',
                'depFile': dep_file.filename,
                'exitCode': result.returncode,
                'lines': len(output_text.splitlines()),
                'chars': len(output_text)
            }
            with open(meta_path, 'w') as f:
                json.dump(meta, f)
            
            # Create preview
            lines = output_text.splitlines()
            preview_lines = lines[:100]
            preview = '\n'.join(preview_lines)
            
            return jsonify({
                'jobId': job_id,
                'exitCode': result.returncode,
                'success': result.returncode == 0,
                'lines': len(lines),
                'chars': len(output_text),
                'preview': preview,
                'logUrl': f'/api/log/{job_id}',
                'downloadUrl': f'/api/download/{job_id}'
            }), 200

        except subprocess.TimeoutExpired:
            logger.error("Timeout")
            return jsonify({'error': 'Timeout'}), 408
        except Exception as e:
            logger.error(f"Exception: {str(e)}")
            logger.error(traceback.format_exc())
            return jsonify({'error': str(e)}), 500

    except Exception as e:
        logger.error(f"Error: {str(e)}")
        logger.error(traceback.format_exc())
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

        # Handle QR file or string
        qr_filename = 'manual-input'
        if 'qrFile' in request.files and request.files['qrFile'].filename != '':
            qr_file = request.files['qrFile']
            qr_file.save(qr_path)
            qr_filename = qr_file.filename
            logger.info(f"QR file uploaded: {qr_filename}")
        elif 'qrString' in request.form and request.form['qrString'].strip():
            qr_string = request.form.get('qrString').strip()
            qr_data = [qr_string]
            with open(qr_path, 'w') as f:
                json.dump(qr_data, f)
            logger.info("QR data created from string input")
        else:
            logger.error("No QR file or string provided")
            return jsonify({'error': 'Missing QR file or string'}), 400

        # Handle crypto file or data
        if 'cryptoFile' in request.files and request.files['cryptoFile'].filename != '':
            crypto_file = request.files['cryptoFile']
            crypto_file.save(crypto_path)
            logger.info("Crypto file uploaded")
        elif all(request.form.get(key, '').strip() for key in ['base64key', 'id', 'sigType', 'cert']):
            try:
                crypto_data = {
                    'base64AESKey': request.form.get('base64key').strip(),
                    'certificateOrPublicKeyMap': {
                        request.form.get('id').strip(): {
                            'id': request.form.get('id').strip(),
                            'signatureDeviceType': request.form.get('sigType').strip(),
                            'signatureCertificateOrPublicKey': request.form.get('cert').strip()
                        }
                    }
                }
                with open(crypto_path, 'w') as f:
                    json.dump(crypto_data, f)
                logger.info("Crypto data created from form input")
            except Exception as e:
                logger.error(f"Failed to create crypto from data: {str(e)}")
                return jsonify({'error': 'Invalid crypto data'}), 400
        else:
            logger.error("No crypto file or data provided")
            return jsonify({'error': 'Missing crypto file or data'}), 400

        logger.info(f"Files saved to {job_dir}")

        if not os.path.exists(RECEIPTS_JAR):
            logger.error(f"RECEIPTS JAR not found: {RECEIPTS_JAR}")
            return jsonify({'error': f'RECEIPTS JAR not found'}), 500

        cmd = ['java', '-Xmx2g', '-jar', RECEIPTS_JAR, '-v', '-f']
        cmd.extend(['-i', qr_path, '-c', crypto_path, '-o', output_dir])

        logger.info(f"Command: {' '.join(cmd)}")

        try:
            result = subprocess.run(cmd, cwd=job_dir, capture_output=True, text=True, timeout=300)
            output_text = result.stdout if result.stdout else ""
            if result.stderr:
                output_text += '\n[STDERR]\n' + result.stderr
            
            logger.info(f"Exit code: {result.returncode}")
            logger.info(f"Output length: {len(output_text)} chars")
            
            # Save full log to file
            log_path = os.path.join(output_dir, 'verification.log')
            with open(log_path, 'w', encoding='utf-8') as f:
                f.write(output_text)
            logger.info(f"Log saved to {log_path}")
            
            # Save metadata
            meta_path = os.path.join(job_dir, 'meta.json')
            meta = {
                'jobId': job_id,
                'timestamp': datetime.now().isoformat(),
                'type': 'receipts',
                'qrFile': qr_filename,
                'exitCode': result.returncode,
                'lines': len(output_text.splitlines()),
                'chars': len(output_text)
            }
            with open(meta_path, 'w') as f:
                json.dump(meta, f)
            
            # Create preview
            lines = output_text.splitlines()
            preview_lines = lines[:100]
            preview = '\n'.join(preview_lines)
            
            return jsonify({
                'jobId': job_id,
                'exitCode': result.returncode,
                'success': result.returncode == 0,
                'lines': len(lines),
                'chars': len(output_text),
                'preview': preview,
                'logUrl': f'/api/log/{job_id}',
                'downloadUrl': f'/api/download/{job_id}'
            }), 200

        except subprocess.TimeoutExpired:
            logger.error("Timeout")
            return jsonify({'error': 'Timeout'}), 408
        except Exception as e:
            logger.error(f"Exception: {str(e)}")
            logger.error(traceback.format_exc())
            return jsonify({'error': str(e)}), 500

    except Exception as e:
        logger.error(f"Error: {str(e)}")
        logger.error(traceback.format_exc())
        return jsonify({'error': str(e)}), 500

@app.route('/api/log/<job_id>')
def get_log(job_id):
    logger.info(f"GET /api/log/{job_id}")
    try:
        log_path = os.path.join(DATA_FOLDER, job_id, 'output', 'verification.log')
        if not os.path.exists(log_path):
            logger.error(f"Log not found: {log_path}")
            return jsonify({'error': 'Log not found'}), 404
        logger.info(f"Sending log: {log_path}")
        return send_file(log_path, mimetype='text/plain', as_attachment=True, download_name=f'verification-{job_id}.log')
    except Exception as e:
        logger.error(f"Error: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/log/<job_id>/page')
def get_log_page(job_id):
    logger.info(f"GET /api/log/{job_id}/page")
    try:
        start = int(request.args.get('start', 0))
        limit = int(request.args.get('limit', 1000))
        
        log_path = os.path.join(DATA_FOLDER, job_id, 'output', 'verification.log')
        if not os.path.exists(log_path):
            logger.error(f"Log not found: {log_path}")
            return jsonify({'error': 'Log not found'}), 404
        
        with open(log_path, 'r', encoding='utf-8') as f:
            lines = f.readlines()
        
        end = min(start + limit, len(lines))
        chunk = ''.join(lines[start:end])
        
        logger.info(f"Returning lines {start}-{end} of {len(lines)}")
        
        return jsonify({
            'start': start,
            'end': end,
            'total': len(lines),
            'chunk': chunk
        }), 200
    except Exception as e:
        logger.error(f"Error: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/download/<job_id>')
def download(job_id):
    logger.info(f"GET /api/download/{job_id}")
    try:
        job_dir = os.path.join(DATA_FOLDER, job_id)

        if not os.path.exists(job_dir):
            logger.error(f"Job dir not found: {job_dir}")
            return jsonify({'error': 'Results not found'}), 404

        zip_path = os.path.join(DATA_FOLDER, f'{job_id}-results')
        zip_file = f'{zip_path}.zip'
        
        # Check if ZIP already exists
        if not os.path.exists(zip_file):
            logger.info(f"Creating ZIP of {job_dir}")
            shutil.make_archive(zip_path, 'zip', os.path.join(DATA_FOLDER), job_id)
        else:
            logger.info(f"Using existing ZIP: {zip_file}")

        if os.path.exists(zip_file):
            logger.info(f"Sending: {zip_file}")
            return send_file(zip_file, mimetype='application/zip', as_attachment=True, download_name=f'results-{job_id}.zip')

        logger.error(f"ZIP file not created: {zip_file}")
        return jsonify({'error': 'Archive creation failed'}), 500

    except Exception as e:
        logger.error(f"Error: {str(e)}")
        logger.error(traceback.format_exc())
        return jsonify({'error': str(e)}), 500

@app.route('/api/jobs')
def list_jobs():
    logger.info("GET /api/jobs")
    try:
        jobs = []
        if os.path.exists(DATA_FOLDER):
            for item in os.listdir(DATA_FOLDER):
                item_path = os.path.join(DATA_FOLDER, item)
                if os.path.isdir(item_path) and item != '__pycache__':
                    meta_path = os.path.join(item_path, 'meta.json')
                    if os.path.exists(meta_path):
                        try:
                            with open(meta_path, 'r') as f:
                                meta = json.load(f)
                            jobs.append(meta)
                        except:
                            pass
        
        # Sort by timestamp descending
        jobs.sort(key=lambda x: x.get('timestamp', ''), reverse=True)
        logger.info(f"Found {len(jobs)} jobs")
        return jsonify({'jobs': jobs}), 200
    except Exception as e:
        logger.error(f"Error: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/cleanup', methods=['POST'])
def cleanup():
    logger.info("POST /api/cleanup")
    try:
        if os.path.exists(DATA_FOLDER):
            for item in os.listdir(DATA_FOLDER):
                item_path = os.path.join(DATA_FOLDER, item)
                try:
                    if os.path.isdir(item_path):
                        shutil.rmtree(item_path)
                    elif os.path.isfile(item_path):
                        os.remove(item_path)
                except Exception as e:
                    logger.warning(f"Failed to delete {item_path}: {str(e)}")
        
        logger.info("Cleanup complete")
        return jsonify({'status': 'ok', 'message': 'All data deleted'}), 200
    except Exception as e:
        logger.error(f"Error: {str(e)}")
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
    logger.info("=" * 60)
    logger.info("Starting RKSV Prüftool")
    logger.info("=" * 60)
    app.run(host='0.0.0.0', port=8080, debug=False)

