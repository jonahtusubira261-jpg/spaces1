import redis
import time
import logging
from django.conf import settings

# Set up logging
logger = logging.getLogger(__name__)

class RedisService:
    def __init__(self):
        # Add these settings if they don't exist in your settings.py
        if not hasattr(settings, 'REDIS_GRADING_QUEUE_KEY'):
            settings.REDIS_GRADING_QUEUE_KEY = 'grading_queue'
        if not hasattr(settings, 'REDIS_AUTO_SUBMIT_KEY'):
            settings.REDIS_AUTO_SUBMIT_KEY = 'auto_submit'
            
        try:
            # Use REDIS_URL from settings if available, otherwise fallback to localhost
            redis_url = getattr(settings, 'REDIS_URL', 'redis://localhost:6379')
            
            if redis_url.startswith('redis://'):
                # Parse URL to get host and port
                import urllib.parse
                parsed = urllib.parse.urlparse(redis_url)
                host = parsed.hostname or 'localhost'
                port = parsed.port or 6379
                password = parsed.password
            else:
                host = 'localhost'
                port = 6379
                password = None
            
            self.redis = redis.Redis(
                host=host,
                port=port,
                password=password,
                db=0,
                decode_responses=True,
                socket_connect_timeout=5
            )
            # Test connection
            self.redis.ping()
            print(f"✅ Redis connected successfully to {host}:{port}")
            logger.info(f"Redis connected successfully to {host}:{port}")
        except Exception as e:
            print(f"❌ Redis connection failed: {str(e)}")
            logger.error(f"Redis connection failed: {str(e)}")
            # In development, create a dummy Redis client that fails gracefully
            if settings.DEBUG:
                print("⚠️ Running in DEBUG mode - Redis features will be simulated")
                self.redis = None
            else:
                raise e
    
    # Attempt Tracking
    def cache_attempt_state(self, attempt_id, data, ttl=None):
        if not self.redis:
            print(f"⚠️ Redis not available - attempt state not cached for {attempt_id}")
            return
            
        try:
            key = f"{settings.REDIS_EXAM_ATTEMPTS_PREFIX}{attempt_id}"
            # Convert all values to strings
            str_data = {k: str(v) for k, v in data.items()}
            self.redis.hset(key, mapping=str_data)
            if ttl:
                self.redis.expire(key, ttl)
            else:
                # Default expiry 24 hours
                self.redis.expire(key, 86400)
            print(f"✅ Cached attempt state for {attempt_id}")
        except Exception as e:
            logger.error(f"Error caching attempt state: {str(e)}")

    def get_attempt_state(self, attempt_id):
        if not self.redis:
            print(f"⚠️ Redis not available - cannot get state for {attempt_id}")
            return {}
            
        try:
            key = f"{settings.REDIS_EXAM_ATTEMPTS_PREFIX}{attempt_id}"
            data = self.redis.hgetall(key)
            print(f"🔍 Got attempt state for {attempt_id}: {data}")
            return data
        except Exception as e:
            logger.error(f"Error getting attempt state: {str(e)}")
            return {}
    
    def delete_attempt_state(self, attempt_id):
        if not self.redis:
            return
            
        try:
            key = f"{settings.REDIS_EXAM_ATTEMPTS_PREFIX}{attempt_id}"
            self.redis.delete(key)
            print(f"🗑️ Deleted attempt state for {attempt_id}")
        except Exception as e:
            logger.error(f"Error deleting attempt state: {str(e)}")
    
    # Grading Queue
    def add_to_grading_queue(self, attempt_id):
        if not self.redis:
            return
            
        try:
            self.redis.lpush(settings.REDIS_GRADING_QUEUE_KEY, attempt_id)
        except Exception as e:
            logger.error(f"Error adding to grading queue: {str(e)}")
    
    def get_next_grading_task(self):
        if not self.redis:
            return None
            
        try:
            return self.redis.rpop(settings.REDIS_GRADING_QUEUE_KEY)
        except Exception as e:
            logger.error(f"Error getting next grading task: {str(e)}")
            return None
    
    # Auto-submission
    def schedule_auto_submit(self, attempt_id, exam_duration_minutes):
        if not self.redis:
            print(f"⚠️ Redis not available - auto-submit not scheduled for {attempt_id}")
            return
            
        try:
            delay_seconds = exam_duration_minutes * 60
            self.redis.zadd(
                settings.REDIS_AUTO_SUBMIT_KEY,
                {attempt_id: time.time() + delay_seconds}
            )
            print(f"⏰ Scheduled auto-submit for {attempt_id} in {exam_duration_minutes} minutes")
        except Exception as e:
            logger.error(f"Error scheduling auto-submit: {str(e)}")
    
    def get_due_auto_submits(self):
        if not self.redis:
            return []
            
        try:
            now = time.time()
            due = self.redis.zrangebyscore(
                settings.REDIS_AUTO_SUBMIT_KEY,
                0,
                now
            )
            if due:
                print(f"⏰ Found {len(due)} due auto-submits")
            return due
        except Exception as e:
            logger.error(f"Error getting due auto submits: {str(e)}")
            return []
    
    def clear_auto_submit(self, attempt_id):
        if not self.redis:
            return
            
        try:
            self.redis.zrem(settings.REDIS_AUTO_SUBMIT_KEY, attempt_id)
            print(f"🗑️ Cleared auto-submit for {attempt_id}")
        except Exception as e:
            logger.error(f"Error clearing auto submit: {str(e)}")
            
    def get_first_attempts(self):
        if not self.redis:
            return []
            
        try:
            pattern = f"{settings.REDIS_EXAM_ATTEMPTS_PREFIX}*"
            keys = self.redis.keys(pattern)
            attempts = []
            for key in keys:
                data = self.redis.hgetall(key)
                if data.get('is_first_attempt') == 'True':
                    attempts.append({
                        'attempt_id': key.replace(settings.REDIS_EXAM_ATTEMPTS_PREFIX, ''),
                        'data': data
                    })
            return attempts
        except Exception as e:
            logger.error(f"Error getting first attempts: {str(e)}")
            return []

# Create singleton instance
redis_service = RedisService()