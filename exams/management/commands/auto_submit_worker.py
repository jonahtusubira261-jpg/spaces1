import time
import logging
import traceback
import requests
from django.core.management.base import BaseCommand
from django.utils import timezone
from django.db import transaction
from django.conf import settings
from exams.services.redis_service import redis_service
from exams.models import ExamAttempt, Answer
from exams.constants import ATTEMPT_STATUS_AUTO_SUBMITTED

logger = logging.getLogger(__name__)

class Command(BaseCommand):
    help = 'Processes auto-submission of timed-out exam attempts'

    def _log_to_file(self, message):
        """Write to log file without emoji"""
        with open("exam_monitor.log", "a", encoding="utf-8") as f:
            f.write(f"[{timezone.now()}] {message}\n")

    def handle(self, *args, **options):
        self.stdout.write("Starting auto-submit worker")
        self._log_to_file("Starting auto-submit worker")
        
        while True:
            try:
                # Check Redis for due auto-submissions
                due_attempts = redis_service.get_due_auto_submits()
                
                for attempt_id in due_attempts:
                    try:
                        with transaction.atomic():
                            attempt = ExamAttempt.objects.select_for_update().get(
                                id=attempt_id,
                                status='IN_PROGRESS'
                            )
                            
                            # Mark as auto-submitted
                            attempt.mark_as_submitted(auto_submitted=True)
                            
                            # Clear from Redis
                            redis_service.clear_auto_submit(attempt_id)
                            redis_service.delete_attempt_state(attempt_id)
                            
                            self._log_to_file(f"Auto-submitted attempt {attempt_id}")
                            self.stdout.write(f"Auto-submitted attempt {attempt_id}")
                            
                    except ExamAttempt.DoesNotExist:
                        # Attempt already submitted, clean up Redis
                        redis_service.clear_auto_submit(attempt_id)
                        continue
                    except Exception as e:
                        self._log_to_file(f"Error processing attempt {attempt_id}: {str(e)}")
                        logger.error(f"Error auto-submitting attempt {attempt_id}: {e}")
                        traceback.print_exc()
                
                # Sleep for a short interval
                time.sleep(5)
                
            except KeyboardInterrupt:
                self._log_to_file("Worker stopped by user")
                self.stdout.write("\nWorker stopped")
                break
                
            except Exception as e:
                self._log_to_file(f"Worker error: {str(e)}")
                logger.error(f"Auto-submit worker error: {e}")
                traceback.print_exc()
                time.sleep(10)  # Wait longer on error