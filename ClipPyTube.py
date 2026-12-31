from pytube import YouTube
from pytube.request import filesize
from rich import print
from rich.markup import escape
from rich.progress import BarColumn, FileSizeColumn, Progress, TextColumn, TotalFileSizeColumn
from rich.table import Table
from concurrent.futures import ThreadPoolExecutor, wait

import pyperclip
import schedule
import argparse
import json
import os
import re
import sys
import threading
import time
import configparser
import pyfiglet


clipboard = []

scriptPath = os.path.dirname(__file__)
downloadPath =  scriptPath + "/clipTube_Downloads"

prog = Progress(FileSizeColumn(),('/'),TotalFileSizeColumn())


def show_progress_bar(stream, chunk, bytes_remaining):
    # video and audio can arrive as two separate streams, so add up the chunks
    prog.update(task, advance=len(chunk))


def on_complete(stream, file_path):
    prog.remove_task(task)
    prog.stop()
    print('[green] Downloaded ', os.path.basename(file_path),'\n')


def download(last_copied):
    youtube = YouTube(last_copied)
    print('[yellow]',youtube.title,'\n')
    youtube.register_on_progress_callback(show_progress_bar)
    youtube.register_on_complete_callback(on_complete)

    stream = None
    for resolution in defaultResolution:
        stream = youtube.streams.get_by_resolution(resolution)
        if stream is not None:
            break
        print('[red]',resolution,'is not available...\n')

    if stream is None:
        print('[red]Video not available...')
        return

    global task
    #python the download function is working so no progress thread
    task = prog.add_task("downloading...", total=stream.filesize)
    prog.start()
    try:
        stream.download(output_path=downloadPath)
    except Exception:
        prog.remove_task(task)
        prog.stop()
        raise

    # progress bar shows even after the download is completed it should be disappear
    # there is no simultanious downloads
    # the clipboard youtube links must be all present in the list


def job():
    last_copied = pyperclip.paste()
    if last_copied not in clipboard and ("www.youtube.com/watch" in last_copied or "youtu.be" in last_copied):
        clipboard.append(last_copied)
        #print("[green]",clipboard[-1],"\n")
        try:
            download(last_copied)
        except Exception as error:
            # an uncaught error here would stop the clipboard watcher
            print('[red]Download failed:', escape(str(error)), '\n')


def run_continuously(interval=1):
    cease_continuous_run = threading.Event()

    class ScheduleThread(threading.Thread):
        @classmethod
        def run(cls):
            while not cease_continuous_run.is_set():
                schedule.run_pending()
                time.sleep(interval)

    continuous_thread = ScheduleThread()
    continuous_thread.start()
    return cease_continuous_run


def make_directory():
    try:

        os.mkdir(downloadPath)
        print("[green]Directory Created!")

    except FileExistsError:
        
        print("[red]Directory Already Exists!")


def make_config():
    # keep the settings the user already has
    if os.path.exists(scriptPath+'/clipTubeConfig.ini'):
        return
    config = configparser.ConfigParser()
    config["defaults"] = {'resolution':'720p,480p,360p,240p,144p', 'parallel':'2'}
    with open(scriptPath+'/clipTubeConfig.ini', 'w') as configfile:
        config.write(configfile)
    

def read_config():
    config = configparser.ConfigParser()
    config.read(scriptPath+'/clipTubeConfig.ini')
    global defaultResolution, defaultParallel
    defaultParallel = config.getint('defaults', 'parallel', fallback=2)
    defaultResolution = [r.strip() for r in config['defaults']['resolution'].split(',')]


# ---- downloading a list of links from a text file ----

LINK = re.compile(r'(?:youtube\.com/(?:watch\?(?:[^\s,]*?&)?v=|shorts/|live/|embed/)|youtu\.be/)([0-9A-Za-z_-]{11})')


def read_links(path):
    with open(path, 'rb') as file:
        raw = file.read()
    # Windows PowerShell saves text files as UTF-16
    text = raw.decode('utf-16' if raw[:2] in (b'\xff\xfe', b'\xfe\xff') else 'utf-8-sig', errors='replace')
    ids = []
    for number, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        found = LINK.findall(line)
        if not found:
            print(f'[yellow]Line {number} has no YouTube video link:', escape(line[:60]))
        ids.extend(found)
    # each video once, in the order of the file
    return ['https://www.youtube.com/watch?v=' + video_id for video_id in dict.fromkeys(ids)]


def look_up(url):
    video = {'url': url, 'title': url, 'status': 'waiting', 'error': None}
    try:
        youtube = YouTube(url)
        video['title'] = youtube.title
        stream = None
        for resolution in defaultResolution:
            stream = youtube.streams.get_by_resolution(resolution)
            if stream is not None:
                break
        if stream is None:
            raise ValueError('none of your resolutions are available')
        video.update(youtube=youtube, stream=stream, size=stream.filesize, length=youtube.length,
                     free='Creative Commons' in json.dumps(youtube.initial_data))
    except Exception as error:
        video.update(status='failed', error=str(error) or type(error).__name__)
    return video


def choose_names(videos):
    # never overwrite a different video that has the same title
    taken = set()
    for video in videos:
        name = video['stream'].default_filename
        path = os.path.join(downloadPath, name)
        if name.lower() in taken or (os.path.exists(path) and not video['stream'].exists_at_path(path)):
            root, extension = os.path.splitext(name)
            name = f"{root} [{video['url'][-11:]}]{extension}"
        taken.add(name.lower())
        video['name'] = name


def ask(videos):
    table = Table('#', 'Title', 'Length', 'Size', 'Licence')
    for number, video in enumerate(videos, 1):
        minutes, seconds = divmod(video['length'] or 0, 60)
        table.add_row(str(number), escape(video['title']), f'{minutes}:{seconds:02}',
                      f"{video['size'] / 1048576:.1f} MB", 'Creative Commons' if video['free'] else 'Standard')
    print(table)
    if not all(video['free'] for video in videos):
        print("[yellow]'Standard' videos need the owner's permission to download.")
    print(f"Total: {sum(video['size'] for video in videos) / 1048576:.1f} MB")
    while True:
        answer = input('Download? y = all, 1,3 = only those, n = none: ').strip().lower()
        if answer in ('y', 'yes'):
            return videos
        if answer in ('n', 'no'):
            return []
        numbers = answer.replace(',', ' ').split()
        if numbers and all(n.isdecimal() and 1 <= int(n) <= len(videos) for n in numbers):
            return [videos[n - 1] for n in sorted({int(n) for n in numbers})]


def save(video, bars, stop):
    if stop.is_set():
        return
    bar = bars.add_task(escape(video['title'][:40]), total=video['size'])
    try:
        if video['stream'].exists_at_path(os.path.join(downloadPath, video['name'])):
            video['status'] = 'already there'
            return
        video['youtube'].register_on_progress_callback(
            lambda stream, chunk, bytes_remaining: bars.update(bar, advance=len(chunk)))
        path = video['stream'].download(output_path=downloadPath, filename=video['name'], interrupt_checker=stop.is_set)
        if path:
            video['status'] = 'saved'
    except Exception as error:
        video.update(status='failed', error=str(error) or type(error).__name__)
    finally:
        bars.remove_task(bar)


def download_all(videos, parallel):
    stop = threading.Event()
    pool = ThreadPoolExecutor(parallel)
    with Progress(TextColumn('{task.description}'), BarColumn(), FileSizeColumn(), '/', TotalFileSizeColumn()) as bars:
        def run(batch, save_one):
            jobs = [pool.submit(save_one, video) for video in batch]
            # short waits, so that ctrl + c works on Windows
            while wait(jobs, timeout=0.5).not_done:
                pass

        def retry(video):
            if stop.is_set():
                return
            # the old download address may have expired, so look it up again
            fresh = look_up(video['url'])
            if fresh['status'] == 'failed':
                video['error'] = fresh['error']
                return
            video.update(youtube=fresh['youtube'], stream=fresh['stream'], size=fresh['size'], status='waiting')
            save(video, bars, stop)

        try:
            run(videos, lambda video: save(video, bars, stop))
            # whatever failed gets a second try, one at a time
            for video in videos:
                if video['status'] == 'failed':
                    run([video], retry)
        except KeyboardInterrupt:
            stop.set()
            print('[yellow]Stopping...')
        finally:
            pool.shutdown(cancel_futures=True)


def download_list(path, parallel):
    try:
        links = read_links(path)
    except OSError as error:
        print('[red]Could not read the list:', escape(str(error)))
        return 1
    if not links:
        print('[red]No YouTube links found in', escape(path))
        return 1
    print(f'Looking up {len(links)} videos...')
    with ThreadPoolExecutor(parallel) as pool:
        videos = list(pool.map(look_up, links))
    found = [video for video in videos if video['status'] != 'failed']
    failed = [video for video in videos if video['status'] == 'failed']
    chosen = ask(found) if found else []
    if chosen:
        choose_names(chosen)
        download_all(chosen, parallel)
    failed += [video for video in chosen if video['status'] == 'failed']
    count = lambda status: sum(video['status'] == status for video in chosen)
    print(f"\n[green]Saved {count('saved')}[/], already there {count('already there')}, "
          f"not chosen {len(found) - len(chosen)}, stopped {count('waiting')}, [red]failed {len(failed)}")
    for video in failed:
        print('[red]Failed:', escape(video['title']), escape(video['url']), '-', escape(video['error']))
    if failed or count('waiting'):
        print('Run the same command to try again. Finished videos are skipped.')
        return 1
    return 0


if __name__ == "__main__":

    parser = argparse.ArgumentParser(description='Download YouTube videos from copied links, or from a text file')
    parser.add_argument('links', nargs='?', help='text file with YouTube links, one per line')
    parser.add_argument('--parallel', type=int, help='downloads at the same time, 1 = one by one')
    args = parser.parse_args()

    banner = pyfiglet.figlet_format('ClipPyTube',font='larry3d')
    print('[red]',banner)
    make_config()
    read_config()
    make_directory()
    if args.links:
        sys.exit(download_list(args.links, max(1, args.parallel or defaultParallel)))
    schedule.every(1).second.do(job)
    stop_run_continuously = run_continuously()
    print("[green]Enter 'q' to quit\n")
    # this produces exception when ctrl + c is pressed
    
    while input() != 'q':
        continue
    stop_run_continuously.set()
    print("Bye...! :hand: ")
