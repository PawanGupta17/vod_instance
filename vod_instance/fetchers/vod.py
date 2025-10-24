import concurrent.futures
import os
from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from datetime import datetime, timedelta, date
from dateutil.relativedelta import relativedelta
from vod_instance.utils.youtube_api import YouTubeAPIManager
from vod_instance.db.models import VideoMaster, VideoStats, ScriptStatus
from pytz import timezone
from vod_instance.utils.logging_setup import setup_logger
logger = setup_logger(__name__)

# Load environment variables
load_dotenv()
DB_USER = os.getenv('DB_USER')
DB_PASSWORD = os.getenv('DB_PASSWORD')
DB_HOST = os.getenv('DB_HOST')
DB_NAME = os.getenv('DB_NAME')
INSTANCE_ID = "vod-instance"
engine = create_engine(f"mysql+pymysql://{DB_USER}:{DB_PASSWORD}@{DB_HOST}/{DB_NAME}",echo=True,pool_size=5,max_overflow=10)
SessionLocal = sessionmaker(bind=engine)

timeZone = timezone('Asia/Kolkata')

def day():
    currentDate = datetime.now(timeZone).date()
    firstDayOfMonth = date(currentDate.year, currentDate.month, 1)
    yesterday = currentDate - timedelta(days=1)
    pweek = currentDate - timedelta(days=6)
    nweek = date(currentDate.year, currentDate.month, 7)
    prev_month = currentDate - relativedelta(months=1)
    prev_month_first_day = date(prev_month.year, prev_month.month, 1)
    sec_day = date(currentDate.year, currentDate.month, 2)
    prev_month_last_day = firstDayOfMonth - relativedelta(days=1)
    return currentDate, firstDayOfMonth, prev_month_first_day, prev_month_last_day, sec_day, yesterday, pweek, nweek

def fetch_video_ids_from_db(session):
    logger.info("Fetching video IDs from DB for last 35 days...")
    current_date = datetime.now(timeZone).date()
    # Calculate date 35 days ago
    start_date = current_date - timedelta(days=35)
    end_date = current_date
    
    logger.info(f"Fetching videos from {start_date} to {end_date}")
    
    query = session.query(VideoMaster.video_id).filter(
        VideoMaster.published_at >= datetime.combine(start_date, datetime.min.time()),
        VideoMaster.published_at <= datetime.combine(end_date, datetime.max.time())
    )
    video_ids = [v.video_id for v in query.all()]
    logger.info(f"Found {len(video_ids)} videos to process")
    return video_ids

def batch_video_ids(video_ids, batch_size=50):
    logger.info(f"Batching {len(video_ids)} video IDs into batches of {batch_size}...")
    batches = []
    for i in range(0, len(video_ids), batch_size):
        batch = video_ids[i:i + batch_size]
        batches.append(batch)
    logger.info(f"Created {len(batches)} batches")
    return batches

def fetch_video_details_batch(video_id_batch, api_manager):
    logger.info(f"Fetching video details for batch of {len(video_id_batch)} videos")
    def get_video_details(youtube):
        params = {
            'part': 'snippet,contentDetails,statistics,status,liveStreamingDetails',
            'id': ','.join(video_id_batch)
        }
        return youtube.videos().list(**params).execute()
    try:
        response = api_manager.make_request(get_video_details, quota_cost=1)
        items = response.get('items', [])
        results = []
        
        # Create a set of received video IDs for easy lookup
        received_video_ids = {item.get('id') for item in items}
        logger.info(f"Received data for {len(received_video_ids)} videos out of {len(video_id_batch)} requested")
        
        # Process videos that have data
        for item in items:
            snippet = item.get('snippet', {})
            stats = item.get('statistics', {})
            content = item.get('contentDetails', {})
            video_data = {
                'video_id': item.get('id'),
                'view_count': int(stats.get('viewCount', 0)) if 'viewCount' in stats else None,
                'like_count': int(stats.get('likeCount', 0)) if 'likeCount' in stats else None,
                'dislike_count': int(stats.get('dislikeCount', 0)) if 'dislikeCount' in stats else None,
                'comment_count': int(stats.get('commentCount', 0)) if 'commentCount' in stats else None,
                'captured_at': datetime.now(),
                'is_fetched': True  # Mark as successfully fetched
            }
            results.append(video_data)
        
        # Handle videos that were not received (deleted/private)
        missing_video_ids = set(video_id_batch) - received_video_ids
        if missing_video_ids:
            logger.warning(f"Videos not found (deleted/private): {missing_video_ids}")
            for missing_video_id in missing_video_ids:
                # Get the previous available data for this video
                previous_data = get_previous_video_stats(missing_video_id)
                video_data = {
                    'video_id': missing_video_id,
                    'view_count': previous_data.get('view_count'),
                    'like_count': previous_data.get('like_count'),
                    'dislike_count': previous_data.get('dislike_count'),
                    'comment_count': previous_data.get('comment_count'),
                    'captured_at': datetime.now(),
                    'is_fetched': False  # Mark as not fetched
                }
                results.append(video_data)
                logger.info(f"Using previous data for missing video {missing_video_id}: views={previous_data.get('view_count')}, likes={previous_data.get('like_count')}")
        
        logger.info(f"Successfully processed {len(results)} videos (including {len(missing_video_ids)} missing videos)")
        return results
    except Exception as e:
        logger.error(f"Error fetching video details for batch: {e}")
        return []

def get_previous_video_stats(video_id):
    """Get the most recent available stats for a video from the database"""
    try:
        session = SessionLocal()
        # Get the most recent stats for this video where is_fetched=True
        latest_stat = session.query(VideoStats).filter(
            VideoStats.video_id == video_id,
            VideoStats.is_fetched == True
        ).order_by(VideoStats.captured_at.desc()).first()
        
        if latest_stat:
            logger.debug(f"Found previous data for video {video_id} from {latest_stat.captured_at}")
            return {
                'view_count': latest_stat.view_count,
                'like_count': latest_stat.like_count,
                'dislike_count': latest_stat.dislike_count,
                'comment_count': latest_stat.comment_count
            }
        else:
            logger.warning(f"No previous data found for video {video_id}")
            return {
                'view_count': None,
                'like_count': None,
                'dislike_count': None,
                'comment_count': None
            }
    except Exception as e:
        logger.error(f"Error fetching previous stats for video {video_id}: {e}")
        return {
            'view_count': None,
            'like_count': None,
            'dislike_count': None,
            'comment_count': None
        }
    finally:
        session.close()

def insert_video_stats(video_stats_dicts, session):
    logger.info(f"Inserting {len(video_stats_dicts)} video stats into database")
    inserted_count = 0
    failed_count = 0
    
    for stats_data in video_stats_dicts:
        video_id = stats_data.get('video_id')
        if not video_id:
            continue
            
        try:
            # Always insert new record for each run
            stat = VideoStats(
                video_id=video_id,
                view_count=stats_data.get('view_count'),
                like_count=stats_data.get('like_count'),
                dislike_count=stats_data.get('dislike_count'),
                comment_count=stats_data.get('comment_count'),
                is_fetched=stats_data.get('is_fetched', True),  # This will be True for fetched, False for missing
                captured_at=stats_data.get('captured_at')
            )
            session.add(stat)
            inserted_count += 1
            logger.debug(f"Inserted stats for video {video_id} with is_fetched={stats_data.get('is_fetched')}")
                
        except Exception as e:
            logger.error(f"Error adding stat for video {video_id}: {e}")
            session.rollback()
            failed_count += 1
    
    try:
        session.commit()
        logger.info(f"Successfully inserted {inserted_count} video stats")
        if failed_count > 0:
            logger.warning(f"Failed to process {failed_count} video stats")
    except Exception as e:
        logger.error(f"Error committing stats: {e}")
        session.rollback()
    finally:
        session.close()

def process_batch(batch):
    logger.info(f"Processing batch of {len(batch)} videos")
    session = SessionLocal()
    api_manager = YouTubeAPIManager(session)
    try:
        video_stats_dicts = fetch_video_details_batch(batch, api_manager)
        if video_stats_dicts:
            insert_video_stats(video_stats_dicts, session)
        else:
            logger.warning(f"No video stats found for batch")
    except Exception as e:
        logger.error(f"Error processing batch: {e}")
        session.rollback()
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
    logger.info('Starting VOD stats collection script')
    session = SessionLocal()
    try:
        video_ids = fetch_video_ids_from_db(session)
        if not video_ids:
            logger.warning("No videos found to process")
            return
        
        batches = batch_video_ids(video_ids, 50)
        logger.info(f"Processing {len(batches)} batches with ThreadPoolExecutor")
        
        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as executor:
            logger.info(f"Submitting {len(batches)} batches to the executor...")
            futures = [executor.submit(process_batch, batch) for batch in batches]
            concurrent.futures.wait(futures)
        
        logger.info(f"✅ VOD stats script completed successfully at {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        update_script_status('completed')
        
    except Exception as e:
        logger.error(f"❌ Error in VOD stats script: {e}")
        update_script_status('failed')
    finally:
        session.close()

if __name__ == "__main__":
    main()
