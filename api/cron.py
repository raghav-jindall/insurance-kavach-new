from http.server import BaseHTTPRequestHandler
import json
import os
import requests
import time
import logging

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

def run_auto_upload():
    # 1. Load config (Hardcoded credentials with environment variable fallback)
    fb_page_id = os.environ.get('FB_PAGE_ID', '1764695957160749')
    fb_access_token = os.environ.get('FB_PAGE_ACCESS_TOKEN', 'EAAVvwC6FbGcBRzusuEMR9FtVvZAmkAaWOfoWDtgloIzNHf8t5O57IkiZBeD8tqJZBTMFwIpcNngjqJR8psqThyDBdiBrYxCZBW5sOXZBzjaZB5rtOjZAPKCBhrN5RiSsDz5Hs7fdYZAo1vySuVXH7TpIS7Yo50tQN3j1Eg45xGn1lmL7B0gPKt9ZCJq8oxsXkKTZCts3Xli8XO6xnSiwG2PCfp5BPZAfKFZAo4aTRPZBN')
    kv_url = os.environ.get('KV_REST_API_URL', 'mock')
    kv_token = os.environ.get('KV_REST_API_TOKEN', 'mock')

    # Facebook credentials are mandatory
    if not fb_page_id or not fb_access_token:
        missing = [k for k, v in [
            ('FB_PAGE_ID', fb_page_id),
            ('FB_PAGE_ACCESS_TOKEN', fb_access_token)
        ] if not v]
        error_msg = f"Missing required environment variables: {', '.join(missing)}"
        logging.error(error_msg)
        return False, error_msg

    # Determine if we should use local storage instead of Redis
    is_mock_kv = not kv_url or kv_url == 'mock' or not kv_token or kv_token == 'mock'
    local_db_path = os.path.join(os.getcwd(), '.local_kv.json')

    # 2. Read caption.txt
    caption_path = os.path.join(os.getcwd(), 'caption.txt')
    if not os.path.exists(caption_path):
        error_msg = "caption.txt not found"
        logging.error(error_msg)
        return False, error_msg
    
    try:
        with open(caption_path, 'r', encoding='utf-8') as f:
            caption = f.read().strip()
    except Exception as e:
        error_msg = f"Failed to read caption.txt: {str(e)}"
        logging.error(error_msg)
        return False, error_msg

    # 3. List photos
    photos_dir = os.path.join(os.getcwd(), 'photos')
    if not os.path.exists(photos_dir) or not os.path.isdir(photos_dir):
        error_msg = "photos/ directory not found"
        logging.error(error_msg)
        return False, error_msg

    valid_extensions = ('.png', '.jpg', '.jpeg', '.gif', '.webp')
    try:
        photos = [f for f in os.listdir(photos_dir) if f.lower().endswith(valid_extensions)]
        photos.sort()
    except Exception as e:
        error_msg = f"Failed to read photos directory: {str(e)}"
        logging.error(error_msg)
        return False, error_msg

    if not photos:
        error_msg = "No photos found in photos/ directory"
        logging.error(error_msg)
        return False, error_msg

    total_photos = len(photos)
    logging.info(f"Found {total_photos} photos in queue.")

    # 4. Fetch current index
    headers = {
        'Authorization': f'Bearer {kv_token}',
        'Content-Type': 'application/json'
    }

    index = 0
    if is_mock_kv:
        logging.info("Redis KV not configured. Using local database (.local_kv.json) for sequence tracking.")
        if os.path.exists(local_db_path):
            try:
                with open(local_db_path, 'r') as f:
                    local_data = json.load(f)
                    index = local_data.get('photo_index', 0)
                logging.info(f"Retrieved index from local DB: {index}")
            except Exception as e:
                logging.warning(f"Failed to read local DB: {e}. Defaulting index to 0.")
        else:
            logging.info("No local DB found. Starting index at 0.")
    else:
        try:
            logging.info("Fetching photo index from Redis KV...")
            res = requests.post(kv_url, headers=headers, json=["GET", "photo_index"])
            res.raise_for_status()
            kv_res = res.json()
            result = kv_res.get('result')
            if result is None:
                logging.info("No index found in Redis. Defaulting to 0.")
            else:
                index = int(result)
                logging.info(f"Retrieved index from Redis: {index}")
        except Exception as e:
            error_msg = f"Failed to retrieve photo index from Redis: {str(e)}"
            logging.error(error_msg)
            return False, error_msg

    # 5. Select photo
    photo_index = index % total_photos
    photo_name = photos[photo_index]
    photo_path = os.path.join(photos_dir, photo_name)
    logging.info(f"Selected photo: {photo_name} (Index: {photo_index} from sequence pointer: {index})")

    # 6. Upload photo to Facebook Page Graph API
    fb_url = f"https://graph.facebook.com/v20.0/{fb_page_id}/photos"
    
    ext = os.path.splitext(photo_name)[1].lower()
    mime_type = 'image/png'
    if ext in ('.jpg', '.jpeg'):
        mime_type = 'image/jpeg'
    elif ext == '.gif':
        mime_type = 'image/gif'
    elif ext == '.webp':
        mime_type = 'image/webp'

    try:
        logging.info(f"Uploading {photo_name} to Facebook Page...")
        with open(photo_path, 'rb') as img_file:
            files_payload = {
                'source': (photo_name, img_file, mime_type)
            }
            data_payload = {
                'message': caption,
                'access_token': fb_access_token
            }
            fb_res = requests.post(fb_url, files=files_payload, data=data_payload, timeout=30)
            fb_data = fb_res.json()
            
            if fb_res.status_code != 200 or 'error' in fb_data:
                error_msg = fb_data.get('error', {}).get('message', 'Unknown Facebook Graph API error')
                logging.error(f"Facebook Graph API upload failed: {error_msg}")
                save_log_history(kv_url, headers, photo_name, photo_index, status="failed", error=error_msg)
                return False, f"Facebook API error: {error_msg}"
            
            post_id = fb_data.get('post_id')
            photo_id = fb_data.get('id')
            logging.info(f"Successfully uploaded photo. Post ID: {post_id}, Photo ID: {photo_id}")
    except Exception as e:
        error_msg = f"Facebook upload request failed: {str(e)}"
        logging.error(error_msg)
        save_log_history(kv_url, headers, photo_name, photo_index, status="failed", error=error_msg)
        return False, error_msg

    # 7. Update index (increment)
    new_index = index + 1
    if is_mock_kv:
        try:
            local_data = {}
            if os.path.exists(local_db_path):
                with open(local_db_path, 'r') as f:
                    local_data = json.load(f)
            local_data['photo_index'] = new_index
            with open(local_db_path, 'w') as f:
                json.dump(local_data, f)
            logging.info(f"Updated local DB index to {new_index}.")
        except Exception as e:
            error_msg = f"Uploaded photo successfully, but failed to write index to local DB: {str(e)}"
            logging.error(error_msg)
            save_log_history(kv_url, headers, photo_name, photo_index, status="success", post_id=post_id, photo_id=photo_id, warning=error_msg)
            return True, error_msg
    else:
        try:
            logging.info(f"Updating Redis index to {new_index}...")
            res = requests.post(kv_url, headers=headers, json=["SET", "photo_index", str(new_index)])
            res.raise_for_status()
        except Exception as e:
            error_msg = f"Uploaded photo successfully, but failed to update Redis index: {str(e)}"
            logging.error(error_msg)
            save_log_history(kv_url, headers, photo_name, photo_index, status="success", post_id=post_id, photo_id=photo_id, warning=error_msg)
            return True, error_msg

    # 8. Save success log
    save_log_history(kv_url, headers, photo_name, photo_index, status="success", post_id=post_id, photo_id=photo_id)
    return True, f"Successfully uploaded {photo_name} (Index: {photo_index}, Post ID: {post_id})"


def save_log_history(kv_url, headers, photo_name, photo_index, status, post_id=None, photo_id=None, error=None, warning=None):
    is_mock_kv = not kv_url or kv_url == 'mock' or not headers or headers.get('Authorization') == 'Bearer mock'
    
    log_entry = {
        "timestamp": int(time.time()),
        "photo": photo_name,
        "index": photo_index,
        "status": status
    }
    if post_id: log_entry["post_id"] = post_id
    if photo_id: log_entry["photo_id"] = photo_id
    if error: log_entry["error"] = error
    if warning: log_entry["warning"] = warning

    if is_mock_kv:
        try:
            local_db_path = os.path.join(os.getcwd(), '.local_kv.json')
            local_data = {}
            if os.path.exists(local_db_path):
                with open(local_db_path, 'r') as f:
                    local_data = json.load(f)
            
            logs = local_data.get('publisher_logs', [])
            logs.insert(0, log_entry)
            local_data['publisher_logs'] = logs[:20]
            
            with open(local_db_path, 'w') as f:
                json.dump(local_data, f)
            logging.info("Saved run history to local JSON database.")
        except Exception as e:
            logging.warning(f"Failed to save local history log: {str(e)}")
    else:
        try:
            log_str = json.dumps(log_entry)
            # LPUSH to publisher_logs list
            requests.post(kv_url, headers=headers, json=["LPUSH", "publisher_logs", log_str], timeout=5)
            # LTRIM to keep latest 20 logs
            requests.post(kv_url, headers=headers, json=["LTRIM", "publisher_logs", "0", "19"], timeout=5)
            logging.info("Saved run history to Redis KV.")
        except Exception as e:
            logging.warning(f"Failed to save run history log to Redis: {str(e)}")


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.handle_request()

    def do_POST(self):
        self.handle_request()

    def handle_request(self):
        # 1. Validate authorization (Hardcoded fallback)
        cron_secret = os.environ.get('CRON_SECRET', 'my_local_cron_secret')
        auth_header = self.headers.get('Authorization')
        
        if cron_secret:
            expected_header = f"Bearer {cron_secret}"
            if auth_header != expected_header:
                self.send_response(401)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({
                    "success": False,
                    "error": "Unauthorized"
                }).encode('utf-8'))
                return

        # 2. Execute upload logic
        success, message = run_auto_upload()
        
        # 3. Output result
        status_code = 200 if success else 500
        self.send_response(status_code)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        
        response_data = {
            "success": success,
            "message": message
        }
        self.wfile.write(json.dumps(response_data).encode('utf-8'))


# Start server when run locally
if __name__ == '__main__':
    from http.server import HTTPServer
    print("Executing locally in server mode...")
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass
        
    port = int(os.environ.get('PORT', 3000))
    server = HTTPServer(('0.0.0.0', port), handler)
    print(f"Local server started on port {port}.")
    
    cron_secret = os.environ.get('CRON_SECRET', 'my_local_cron_secret')
    print("\n--- To test, run the following curl command in a separate terminal ---")
    print(f"curl -H \"Authorization: Bearer {cron_secret}\" http://localhost:{port}/api/cron")
    print("----------------------------------------------------------------------\n")
    
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping local server...")
        server.server_close()

