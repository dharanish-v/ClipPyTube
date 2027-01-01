# ClipPyTube
ClipPyTube - A Youtube Downloader for the fast kind


A youtube video downloader without pasting the link anywhere, this just works with you copying the link
(copied links are downloaded one at a time)

## How to Download
Run ClipPyTube.py
Open a browser and Go to Youtube.com
Just copy the link of youtube video
video will be downloaded


## To download a list of links
Put the links in a text file, one per line. Lines starting with # are ignored.

    python ClipPyTube.py links.txt

It shows the title, size and licence of every video and asks before downloading. Two videos download at the same time, and any that fail are tried again one by one. To download one by one from the start:

    python ClipPyTube.py links.txt --parallel 1

Run the same command again to continue a list. Finished videos are skipped.
Only download videos you own or have permission to use.

## To install requirements
pip install -r requirements.txt

### Additional requirements
Python 3.11 or newer

ffmpeg, to join the video and audio (YouTube sends them separately for most videos)

#### For Linux
install xclip using the package manager
