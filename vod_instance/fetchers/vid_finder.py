import os
from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from vod_instance.db.models import ChannelMaster, VideoMaster, ScriptStatus
from vod_instance.utils.youtube_api import YouTubeAPIManager
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
import isodate
from vod_instance.utils.logging_setup import setup_logger
logger = setup_logger(__name__)

load_dotenv()
DB_USER = os.getenv('DB_USER')
DB_PASSWORD = os.getenv('DB_PASSWORD')
DB_HOST = os.getenv('DB_HOST')
DB_NAME = os.getenv('DB_NAME')
INSTANCE_ID = "vod-instance"
engine = create_engine(f"mysql+pymysql://{DB_USER}:{DB_PASSWORD}@{DB_HOST}/{DB_NAME}")
SessionLocal = sessionmaker(bind=engine)

def fetch_channel_ids(session):
    logger.info("Fetching channel IDs...")
    return [c.channel_id for c in session.query(ChannelMaster).all()]

def load_recent_video_ids(session, days_back=35):
    """Load only recent video IDs into memory for fast lookups"""
    logger.info(f"Loading recent video IDs (last {days_back} days) into memory...")
    cutoff_date = datetime.now() - timedelta(days=days_back)
    recent_videos = session.query(VideoMaster.video_id).filter(
        VideoMaster.published_at >= cutoff_date
    ).all()
    recent_ids = {v.video_id for v in recent_videos}
    logger.info(f"Loaded {len(recent_ids)} recent video IDs into memory")
    return recent_ids

def video_exists_in_database(session, video_id):
    """Database query for older videos (fallback method)"""
    return session.query(VideoMaster).filter_by(video_id=video_id).first() is not None

def video_exists_hybrid(video_id, recent_ids, session):
    """Hybrid approach: check memory first, then database if needed"""
    if video_id in recent_ids:
        return True  # Fast memory lookup
    
    # Fallback to database for older videos
    return video_exists_in_database(session, video_id)

def insert_new_video(session, video_data):
    video = VideoMaster(**video_data)
    session.add(video)
    session.commit()
    logger.info("Data Inserted Successfully")

def fetch_video_details(youtube, video_id):
    request = youtube.videos().list(
        part='snippet,contentDetails,liveStreamingDetails',
        id=video_id
    )
    response = request.execute()
    items = response.get('items', [])
    if not items:
        return None
    item = items[0]
    snippet = item.get('snippet', {})
    content_details = item.get('contentDetails', {})
    live_details = item.get('liveStreamingDetails', {})
    
    # Parse published_at datetime properly
    published_at_str = snippet.get('publishedAt')
    published_at = None
    if published_at_str:
        try:
            from dateutil.parser import isoparse
            published_at = isoparse(published_at_str).replace(tzinfo=None)
        except Exception as e:
            logger.error(f"Error parsing published_at for video {video_id}: {e}")
            published_at = None
    
    # Parse fields for VideoMaster
    video_data = {
        'video_id': video_id,
        'channel_id': snippet.get('channelId'),
        'title': snippet.get('title'),
        'description': snippet.get('description'),
        'published_at': published_at,
        'duration': None,  # parse ISO 8601 duration if needed
        'quality': None,  # Not available directly
        'language': snippet.get('defaultAudioLanguage'),
        'tags': ','.join(snippet.get('tags', [])) if snippet.get('tags') else None,
        'hash_tags': ','.join(snippet.get('tags', [])) if snippet.get('tags') else None,
        'thumbnail': snippet.get('thumbnails', {}).get('default', {}).get('url'),
        'is_short': False,  # Not available directly, can infer from duration if needed
        'is_vod': False if live_details else True,
        'is_live': True if live_details else False,
        'is_age_restricted': 'ageRestricted' in snippet.get('contentRating', {}),
    }
    # Parse duration (ISO 8601 to seconds)
    iso_duration = content_details.get('duration')
    if iso_duration:
        try:
            video_data['duration'] = int(isodate.parse_duration(iso_duration).total_seconds())
        except Exception:
            video_data['duration'] = None
    # Infer is_short (YouTube Shorts are <= 60s)
    if video_data['duration'] is not None:
        video_data['is_short'] = video_data['duration'] <= 60
    return video_data

def fetch_new_videos_for_channel(channel_id, yt_manager, recent_video_ids):
    print(f"Fetching new videos for channel {channel_id}...")
    logger.info(f"Fetching new videos for channel {channel_id}...")
    session = SessionLocal()
    try:
        next_page_token = None
        
        while True:
            def service_fn(youtube):
                params = {
                    'part': 'contentDetails',
                    'channelId': channel_id,
                    'maxResults': 50  # YouTube's default max per page
                }
                if next_page_token:
                    params['pageToken'] = next_page_token
                return youtube.activities().list(**params).execute()
            
            response = yt_manager.make_request(service_fn, quota_cost=1)
            
            # Process current page of results
            for item in response.get('items', []):
                video_id = item.get('contentDetails', {}).get('upload', {}).get('videoId')
                if video_id and not video_exists_hybrid(video_id, recent_video_ids, session):
                    # Fetch video details using the yt_manager
                    def video_service_fn(youtube):
                        return fetch_video_details(youtube, video_id)
                    video_data = None
                    try:
                        video_data = yt_manager.make_request(video_service_fn, quota_cost=1)
                    except Exception as e:
                        logger.error(f"Error fetching details for video {video_id}: {e}")
                    if video_data:
                        insert_new_video(session, video_data)
                        # Add to recent IDs to avoid duplicates within the same run
                        recent_video_ids.add(video_id)
            
            # Check if there are more pages
            next_page_token = response.get('nextPageToken')
            if not next_page_token:
                logger.info(f"No more pages for channel {channel_id}")
                break
                
            logger.info(f"Fetching next page for channel {channel_id}...")
            
    except Exception as e:
        logger.error(f"Thread error [channel {channel_id}]: {e}")
    finally:
        session.close()

def update_script_status(status):
    """Update script status in database"""
    try:
        session = SessionLocal()
        
        # Check if status record exists
        existing_status = session.query(ScriptStatus).filter(
            ScriptStatus.instance_id == INSTANCE_ID
        ).first()
        
        if existing_status:
            existing_status.status = status
            existing_status.updated_at = datetime.now()
        else:
            new_status = ScriptStatus(
                instance_id=INSTANCE_ID,
                status=status
            )
            session.add(new_status)
        
        session.commit()
        session.close()
        logger.info(f"Script status updated to: {status}")
    except Exception as e:
        logger.error(f"Error updating script status: {e}")

def main():
    # Fetch all channel IDs once (outside threads)
    session = SessionLocal()
    try:
        channel_ids = fetch_channel_ids(session)
        # Load recent video IDs into memory (hybrid approach)
        recent_video_ids = load_recent_video_ids(session, days_back=30)
    finally:
        session.close()

    print(f"Channel IDs: {channel_ids}")

    def thread_task(channel_id):
        session = SessionLocal()
        try:
            yt_manager = YouTubeAPIManager(session)
            fetch_new_videos_for_channel(channel_id, yt_manager, recent_video_ids)
            session.commit()
        except Exception as e:
            session.rollback()
            logger.error(f"Thread error [channel {channel_id}]: {e}")
        finally:
            session.close()

    with ThreadPoolExecutor(max_workers=5) as executor:
        futures = [executor.submit(thread_task, ch_id) for ch_id in channel_ids]
        for future in as_completed(futures):
            future.result()

    # Update script status to completed
    update_script_status('completed')
    logger.info(f"Task Complete - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")

if __name__ == '__main__':
    main()

