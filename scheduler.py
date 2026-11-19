import threading
from datetime import datetime, timedelta
from apscheduler.schedulers.background import BackgroundScheduler
from database import get_setting, set_setting, get_latest_scrape_time
from scrapers.manager import run_sync_scrape_all, get_scraping_status

scheduler = BackgroundScheduler(daemon=True)
_scheduler_lock = threading.Lock()

def calculate_next_run_time(interval_minutes: int) -> datetime:
    """
    Intelligently determines the first run time of the scheduled job:
    If the elapsed time since the last scan exceeds interval_minutes (or if never scanned),
    the job is considered overdue and runs immediately (after 5 seconds).
    Otherwise, it runs at (last_scraped_at + interval_minutes).
    """
    latest_str = get_setting("last_scheduler_run") or get_latest_scrape_time()
    if not latest_str:
        return datetime.now() + timedelta(seconds=5)

    try:
        latest_dt = datetime.strptime(latest_str, "%Y-%m-%d %H:%M:%S")
        elapsed_seconds = (datetime.now() - latest_dt).total_seconds()
        interval_seconds = interval_minutes * 60

        if elapsed_seconds >= interval_seconds:
            # Overdue: run in 5 seconds
            return datetime.now() + timedelta(seconds=5)
        else:
            remaining_seconds = max(5, int(interval_seconds - elapsed_seconds))
            return datetime.now() + timedelta(seconds=remaining_seconds)
    except Exception:
        return datetime.now() + timedelta(seconds=5)

def scheduled_job():
    status = get_scraping_status()
    if status["is_scraping"]:
        print("[Scheduler] Scansione già in corso, salto esecuzione schedulata.")
        return
    print("[Scheduler] Avvio controllo periodico programmato...")
    try:
        set_setting("last_scheduler_run", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    except Exception as err:
        print(f"[Scheduler] Errore salvataggio timestamp ultima esecuzione: {err}")

    thread = threading.Thread(target=run_sync_scrape_all, daemon=True)
    thread.start()

def start_scheduler():
    with _scheduler_lock:
        if not scheduler.running:
            try:
                interval_str = get_setting("scrape_interval_minutes", "60")
                minutes = max(5, int(interval_str))
            except (ValueError, TypeError):
                minutes = 60

            next_run = calculate_next_run_time(minutes)
            scheduler.add_job(
                scheduled_job,
                "interval",
                minutes=minutes,
                id="crawler_periodic_job",
                replace_existing=True,
                next_run_time=next_run,
                misfire_grace_time=3600,
                coalesce=True,
                max_instances=1
            )
            scheduler.start()
            print(f"[Scheduler] Avviato con successo. Intervallo: {minutes} minuti. Prossima esecuzione: {next_run.strftime('%Y-%m-%d %H:%M:%S')}")

def update_scheduler_interval(minutes: int):
    with _scheduler_lock:
        minutes = max(5, int(minutes))
        try:
            set_setting("scrape_interval_minutes", str(minutes))
        except Exception:
            pass

        next_run = calculate_next_run_time(minutes)

        if not scheduler.running:
            start_scheduler()
            return

        # Re-add job with calculated next_run_time so overdue jobs run immediately
        scheduler.add_job(
            scheduled_job,
            "interval",
            minutes=minutes,
            id="crawler_periodic_job",
            replace_existing=True,
            next_run_time=next_run,
            misfire_grace_time=3600,
            coalesce=True,
            max_instances=1
        )
        print(f"[Scheduler] Intervallo aggiornato a {minutes} minuti. Prossima esecuzione: {next_run.strftime('%Y-%m-%d %H:%M:%S')}")

def get_scheduler_info():
    with _scheduler_lock:
        is_running = scheduler.running
        job = scheduler.get_job("crawler_periodic_job") if is_running else None
        next_run = None
        if job and job.next_run_time:
            next_run = job.next_run_time.strftime("%Y-%m-%d %H:%M:%S")

        last_run = get_setting("last_scheduler_run", None)
        if not last_run or last_run == "Non ancora eseguita":
            last_run = get_latest_scrape_time() or "Non ancora eseguita"

        interval = get_setting("scrape_interval_minutes", "60")
        try:
            int_minutes = int(interval)
        except (ValueError, TypeError):
            int_minutes = 60

        return {
            "is_running": is_running,
            "interval_minutes": int_minutes,
            "next_run": next_run,
            "last_run": last_run
        }

def trigger_scheduled_job_now():
    """Manually triggers scheduled_job immediately in background."""
    thread = threading.Thread(target=scheduled_job, daemon=True)
    thread.start()
    return True

def stop_scheduler():
    with _scheduler_lock:
        if scheduler.running:
            scheduler.shutdown(wait=False)
            print("[Scheduler] Schedulatore arrestato.")
