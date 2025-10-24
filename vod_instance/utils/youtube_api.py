import os
from dotenv import load_dotenv
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from datetime import datetime
from sqlalchemy import and_, asc
from vod_instance.db.models import APIKey
from vod_instance.utils.logging_setup import setup_logger
logger = setup_logger(__name__)

class YouTubeAPIManager:
    def __init__(self, session, script_type=None):
        self.session = session
        load_dotenv()
        self.script_type = script_type if script_type is not None else os.getenv('SCRIPT_TYPE')

    def get_available_key(self):
        filters = [
            APIKey.status == 'ACTIVE',
            APIKey.quota_used < APIKey.quota_limit,
        ]
        if self.script_type:
            filters.append(APIKey.script_type == self.script_type)

        # Sequential selection: fixed order by creation, then key id
        return (
            self.session
            .query(APIKey)
            .filter(and_(*filters))
            .order_by(asc(APIKey.created_at), asc(APIKey.key_id))
            .first()
        )

    def get_actual_api_key(self, key_obj):
        # key_obj.api_key now stores the reference, e.g., 'YOUTUBE_API_KEY_1'
        api_key_ref = key_obj.api_key
        api_key = os.environ.get(api_key_ref)
        if not api_key:
            raise Exception(f"API key for reference '{api_key_ref}' not found in environment variables.")
        return api_key

    def mark_key_status(self, key_obj, status):
        key_obj.status = status
        key_obj.updated_at = datetime.utcnow()
        self.session.commit()

    def update_quota(self, key_obj, quota_cost):
        key_obj.quota_used += quota_cost
        key_obj.last_used = datetime.utcnow()
        self.session.commit()

    def make_request(self, service_function, quota_cost=1, max_retries=3):
        attempts = 0
        while attempts < max_retries:
            key_obj = self.get_available_key()
            if not key_obj:
                raise Exception("All API keys are exhausted.")
            
            try:
                api_key = self.get_actual_api_key(key_obj)
                youtube = build("youtube", "v3", developerKey=api_key)
                response = service_function(youtube)
                self.update_quota(key_obj, quota_cost)
                return response
            
            except HttpError as e:
                if e.resp.status in [403, 429]:
                    self.mark_key_status(key_obj, 'QUOTA_EXCEEDED')
                elif e.resp.status == 400:
                    self.mark_key_status(key_obj, 'INVALID')
                else:
                    raise  # re-raise other HttpErrors
                attempts += 1  # try with another key
            except Exception as ex:
                logger.error(f"Unexpected error occured {ex}")
                raise

        raise Exception("All API keys exhausted or failed after retries.")

