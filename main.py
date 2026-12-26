import argparse
import requests
import json
from pprint import pprint as pp
import urllib
import config as cfg
import os
from create_metadata import write_metadata


def createFolder(directory):
    try:
        if not os.path.exists(directory):
            os.makedirs(directory)
    except OSError:
        print('Error: Creating directory. ' + directory)

def testIcePortalReachable():
    url = "https://iceportal.de/api1/rs/page/hoerbuecher"
    response = requests.get(url, headers=cfg.headers)
    # response.content.
    if response.status_code == 200 and len(response.text) > 100:
        return True
    else:
        return False


def getAllAudiobooks():
    audiobooks = []
    url = "https://iceportal.de/api1/rs/page/hoerbuecher"
    response = requests.get(url, headers=cfg.headers)
    # extract titles
    json_data = json.loads(response.text)
    items = json_data["teaserGroups"][0]["items"]
    for item in items:
        if item.get("type") == "adCard":
            continue
        nav = item.get("navigation")
        if not nav or "href" not in nav:
            continue
        name = str(nav["href"])
        itemtype = str(item.get("subtitle", ""))
        startwith = name[:4]
        
        # check if itemtype is not Podcast
        if itemtype != "Podcast" and startwith != "http":
            audiobooks.append(name)
    return audiobooks

def downloadAudiobook(title):
    titleshort = title.split("/")[2]
    print("Downloading audiobook: {}".format(title))
    boolTest = False
    jsonFilePath = "audiobooks/{}/{}.json".format(titleshort, titleshort)
    countFilePath = "audiobooks/{}/{}.count".format(titleshort, titleshort)
    doneFilePath = "audiobooks/{}/{}.done".format(titleshort, titleshort)

    if os.path.exists(doneFilePath):
        print("audiobook exists")
        return

 
    url = "https://iceportal.de/api1/rs/page{}".format(title)
    responseChapter = requests.get(url, headers=cfg.headers)

    createFolder('./audiobooks/{}'.format(titleshort))

    # extract chapters
    json_data = json.loads(responseChapter.text)
    
    playlist = json_data.get("files")
    if not playlist:
        print("Skipping audiobook without files: {}".format(title))
        return

    picture = json_data.get("picture") or {}
    itemcover = picture.get("src")
    if not itemcover and picture.get("images"):
        itemcover = picture["images"][0].get("src")
    if itemcover:
        urlcover = "https://iceportal.de/{}".format(str(itemcover).lstrip("/"))
        imgsavePath = "audiobooks/{}/cover.jpg".format(titleshort)
        imgdata = requests.get(urlcover)
        with open(imgsavePath, "wb+") as imgcode:
            imgcode.write(imgdata.content)
   
    # extract downloadPath for each chapter
    downloadPath = []
    if boolTest:
        return
    
    count2 = 0
    for chapter in playlist:
        chapterPath = chapter["path"]
        url = "https://iceportal.de/api1/rs/{}".format(chapterPath)
        responseDownloadPath = requests.get( url, headers=cfg.headers, cookies=cfg.cookies)
        json_data2 = json.loads(responseDownloadPath.text)
        path = json.loads(responseDownloadPath.text)["path"]
        count2 = count2+1
        jsonFilePath2 = "audiobooks/{}/{}.{}.json".format(titleshort, titleshort, str(count2))
        with open(jsonFilePath2, "w") as jsonFile:
            jsonFile.write(json.dumps(json_data2, indent=4))
        # print("url:{}, path:{}".format(url, path))
        downloadPath.append(path)

    # download each track
    count = 0
    if os.path.exists(countFilePath):
        with open(countFilePath, "r") as countFile:
            count = int(countFile.read())
            if count >= len(downloadPath):
                print("audiobook exists")
                with open(jsonFilePath, "w") as jsonFile:
                    jsonFile.write(json.dumps(json_data, indent=4))
                with open(doneFilePath, "w") as doneFile:
                    doneFile.write("done")
                return

    for counter, track in enumerate(downloadPath):
        print("{}/{}".format(counter+1, len(downloadPath)))
        url = "https://iceportal.de{}".format(track)
        ext = track.split(".")[-1]
        # ext = "mp4"
        print("url:{}".format(url))
        audio = requests.get(url)
        savePath = "audiobooks/{}/{}_".format(titleshort, titleshort)+str(counter+1)+"."+ext

        if count == (counter+1) and os.path.exists(savePath):
            os.remove(savePath)

        if os.path.exists(savePath):
            print("Chapter already exists")
            continue

        with open(savePath, "wb+") as code:
            code.write(audio.content)

        with open(countFilePath, "w") as countFile:
            countFile.write(str(counter+1))

    with open(jsonFilePath, "w") as jsonFile:
        jsonFile.write(json.dumps(json_data, indent=4))
    
    with open(doneFilePath, "w") as doneFile:
        doneFile.write("done")

def getAllPDFs():
    PDFs = []
    url = "https://iceportal.de/api1/rs/page/zeitungskiosk"
    response = requests.get(url, headers=cfg.headers, cookies=cfg.cookies)
    # extract titles
    json_data = json.loads(response.text)
    items = json_data["teaserGroups"][0]["items"]
    for item in items:
        if item.get("type") == "adCard":
            continue
        nav = item.get("navigation")
        if not nav or "href" not in nav:
            continue
        name = str(nav["href"])
        if name.startswith("http"):
            continue
        PDFs.append(name)

    return PDFs


def downloadPDF(title):
    if title == "/speisekarte":
        return
    print("Downloading PDF: {}".format(title))
    url = "https://iceportal.de/api1/rs/page{}".format(title)
    responseChapter = requests.get(url, headers=cfg.headers, cookies=cfg.cookies)
    # extract chapters
    json_data = json.loads(responseChapter.text)
    nav = json_data.get("navigation")
    if not nav or "href" not in nav:
        print("Skipping PDF without download link: {}".format(title))
        return
    itemurl = str(nav["href"])
    itemdate = str(json_data.get("date", "unknown"))
    # titleshort = str(json_data["title"])
    titlefolder = title.split("/")[-1]
    filePath = 'zeitungskiosk/{}'.format(titlefolder)
    # neu, das der bisherige shorttitle 
    # filePath = title
    createFolder(filePath)
    url = "https://iceportal.de/{}".format(itemurl)
    savePath = "zeitungskiosk/{}/{}-{}".format(titlefolder,itemdate,titlefolder)+".pdf"
    fileDonePath = "zeitungskiosk/{}/{}-{}".format(titlefolder,itemdate,titlefolder)+".done"
    fileJsonPath = "zeitungskiosk/{}/{}-{}".format(titlefolder,itemdate,titlefolder)+".json"
    if os.path.exists(fileJsonPath):
        os.remove(fileJsonPath)
    with open(fileJsonPath, "w") as jsonFile:
        jsonFile.write(json.dumps(json_data, indent=4))


    if os.path.exists(fileDonePath):
        print("PDF already exists")
        with open(fileDonePath, "w") as code:
            code.write("done")
        return
    #Delete old done files
    for file in os.listdir(filePath):
        if file.endswith(".done"):
            os.remove(os.path.join(filePath, file))
    # download PDF 
    pdffile = requests.get(url)

    with open(savePath, "wb+") as code:
            code.write(pdffile.content)
    # create done file
    with open(fileDonePath, "w") as code:
            code.write("done")

def parse_args():
    parser = argparse.ArgumentParser(
        description="Download newspapers/magazines and audiobooks from the DB ICE Portal."
    )
    parser.add_argument(
        "-n", "--newspapers", "--pdfs", "--zeitungen",
        dest="newspapers",
        action="store_true",
        help="Download newspapers and magazines (Zeitungskiosk) only.",
    )
    parser.add_argument(
        "-a", "--audiobooks",
        dest="audiobooks",
        action="store_true",
        help="Download audiobooks (Hörbücher) only.",
    )
    return parser.parse_args()


def main():
    args = parse_args()
    download_newspapers = args.newspapers or not args.audiobooks
    download_audiobooks = args.audiobooks or not args.newspapers

    # test if iceportal is reachable
    if not testIcePortalReachable():
        print("Iceportal not reachable")
        exit()

    if download_newspapers:
        PDFs = getAllPDFs()
        createFolder('./zeitungskiosk')
        for PDF in PDFs:
            downloadPDF(str(PDF))

    if download_audiobooks:
        audiobooks = getAllAudiobooks()
        createFolder('./audiobooks')
        for book in audiobooks:
            downloadAudiobook(str(book))
            # metadata.json for Audiobookshelf (an existing one is kept)
            write_metadata("audiobooks/{}".format(str(book).split("/")[2]))


if __name__ == "__main__":
    main()
