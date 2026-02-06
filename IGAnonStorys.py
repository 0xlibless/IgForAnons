from playwright.sync_api import sync_playwright
import json
import time
import random
import requests
import argparse
import os
from datetime import datetime
from io import BytesIO
from PIL import Image
from term_image.image import AutoImage

def load_proxies(proxy_file):
    try:
        with open(proxy_file, 'r') as f:
            proxies = [line.strip() for line in f if line.strip()]
        random.shuffle(proxies) 
        return proxies
    except FileNotFoundError:
        return []

def get_next_proxy(proxies, used_proxies):
    available = [p for p in proxies if p not in used_proxies]
    if not available:
        used_proxies.clear()
        available = proxies
    
    if available:
        proxy = random.choice(available)
        used_proxies.add(proxy)
        return proxy
    return None

def showInTerminal(mediaUrl, proxy=None, output_dir=None, filename_prefix=None):
    try:
        print(f"\n[+] Descargando: {mediaUrl[:60]}...")
        proxies_dict = {"http": proxy, "https": proxy} if proxy else None
        timeout_sec = 30 
        
        try:
            if proxy:
                print(f"[+] Usando proxy: {proxy}")
            response = requests.get(mediaUrl, proxies=proxies_dict, timeout=timeout_sec)
            response.raise_for_status()
        except requests.RequestException as e:
            if proxy:
                response = requests.get(mediaUrl, timeout=timeout_sec)
                response.raise_for_status()
            else:
                raise e
        
        content_type = response.headers.get('content-type', '')
        
        local_path = None
        if output_dir:
            try:
                abs_output_dir = os.path.abspath(output_dir)
                if not os.path.exists(abs_output_dir):
                    os.makedirs(abs_output_dir, exist_ok=True)

                ext = ".jpg"  
                if "video" in content_type or ".mp4" in mediaUrl:
                    ext = ".mp4"

                if filename_prefix:
                    filename = f"{filename_prefix}{ext}"
                else:
                    filename = f"story_{int(time.time()*1000)}{ext}"
                    
                local_path = os.path.join(abs_output_dir, filename)

                with open(local_path, 'wb') as f:
                    f.write(response.content)
                
                file_size = os.path.getsize(local_path)                
            except Exception as e:
                print(f"[-] Error al guardar archivo; {e}")

        content_type = response.headers.get('content-type', '')
        
        if 'video' in content_type or '.mp4' in mediaUrl.lower():
            import tempfile
            import subprocess
            
            is_temp = False
            video_path = None
            frame_path = None
            
            try:
                if local_path and os.path.exists(local_path): 
                    video_path = local_path
                    is_temp = False
                else:
                    with tempfile.NamedTemporaryFile(suffix='.mp4', delete=False) as tmp_video:
                        tmp_video.write(response.content)
                        video_path = tmp_video.name
                    is_temp = True
                
                frame_path = video_path.replace('.mp4', '_frame.jpg')
                
                subprocess.run([
                    'ffmpeg', '-i', video_path, '-vframes', '1', 
                    '-q:v', '2', frame_path, '-y'
                ], capture_output=True, check=True)
                
                img = Image.open(frame_path)
                term_img = AutoImage(img)
                term_img.height = 40  
                print(term_img)
                
            except subprocess.CalledProcessError:
                print("[-] Error: ffmpeg no disponible")
            except Exception as e:
                print(f"[-] Error extrayendo frame: {e}")
            finally:
                try:
                    if is_temp and video_path and os.path.exists(video_path):
                        os.unlink(video_path)
                    if frame_path and os.path.exists(frame_path):
                        os.unlink(frame_path)
                except Exception:
                    pass
        else:
            img = Image.open(BytesIO(response.content))
            term_img = AutoImage(img)
            term_img.height = 40 
            print(term_img)
            
    except requests.RequestException as e:
        print(f"[-] Error descargando: {e}")
    except Exception as e:
        print(f"[-] Error mostrando imagen: {e}")

def fetch_stories(username, proxies=None):
    # Bart no le digas a nadie pero estamos usando un sitio de terceros para correr este programa, douh
    used_proxies = set()
    attempt = 0
    
    while True:  
        current_proxy = None
        proxy_server = None
        
        if proxies:
            proxy_address = get_next_proxy(proxies, used_proxies)
            if proxy_address:
                current_proxy = f"http://{proxy_address}"
                proxy_server = {"server": current_proxy}
                print(f"[+] Usando proxy: {proxy_address}")
        
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True, proxy=proxy_server)
                
                context = browser.new_context(
                    user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36",
                    viewport={'width': 1280, 'height': 720},
                    extra_http_headers={
                        "Accept": "application/json, text/plain, */*",
                        "Accept-Language": "es-ES,es;q=0.9,en;q=0.8",
                        "Origin": "https://anonstories.com",
                        "Referer": "https://anonstories.com/storiesig",
                    }
                )
                
                page = context.new_page()

                print(f"[+] Abriendo anonstories para: {username}")
                page.goto("https://anonstories.com/", wait_until="domcontentloaded")
                time.sleep(2)
                page.goto("https://anonstories.com/storiesig", wait_until="domcontentloaded")

                page.wait_for_selector(".search-input")
                
                for char in username:
                    page.type(".search-input", char, delay=random.randint(50, 100))
                
                time.sleep(1)

                
                story_response = {}
                try:
                    with page.expect_response(
                        lambda res: "/api/v1/story" in res.url and res.request.method == "POST",
                        timeout=30000
                    ) as response_info:
                        page.keyboard.press("Enter")
                    
                    response = response_info.value
                    
                    if response.status == 403:
                        print(f"[^] Error 403 - Bloqueado. Rotando proxy... (Intento {attempt + 1})")
                        browser.close()
                        time.sleep(2)
                        attempt += 1
                        continue
                    
                    story_response = response.json()
                    browser.close()
                    return story_response, current_proxy
                        
                except Exception as e:
                    print(f"[-] Error: {e}")
                    browser.close()
                    print(f"[-] Reintentando con otro proxy... (Intento {attempt + 2})")
                    time.sleep(2)
                    attempt += 1
                    continue
                        
        except Exception as e:
            print(f"[-] Error al iniciar navegador: {e}")
            print(f"[-] Reintentando... (Intento {attempt + 2})")
            time.sleep(2)
            attempt += 1
            continue

def main():
    parser = argparse.ArgumentParser(
        description='Chusmea instagram tranquilo, sin cuenta y sin registro. Hasta sin iplog (si usas proxy)',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Ejemplos de uso:
  python main.py cristinafkirchner
  python main.py cristinafkirchner --proxies proxies.txt
  python main.py cristinafkirchner -p proxies.txt
        """
    )
    
    parser.add_argument(
        'username',
        help='Nombre de usuario de Instagram'
    )
    
    parser.add_argument(
        '-p', '--proxies',
        help='Archivo de texto con lista de proxies (formato: IP:PUERTO)',
        default=None
    )
    
    args = parser.parse_args()
    
    proxies = None
    if args.proxies:
        proxies = load_proxies(args.proxies)
        if proxies:
            print(f"✓ Cargados {len(proxies)} proxies desde {args.proxies}")
        else:
            print("[-] Continuando sin proxies...")

    story_response, used_proxy = fetch_stories(args.username, proxies)
    
    if used_proxy:
        print(f"\n✓ Historias obtenidas exitosamente usando proxy: {used_proxy}")
    else:
        print(f"\n✓ Historias obtenidas exitosamente sin proxy")
        
    if story_response and story_response.get("stories"):
        today = datetime.now().strftime("%d-%m-%Y_%H-%M")
        output_dir = f"{args.username}({today})"
        os.makedirs(output_dir, exist_ok=True)
    else:
        output_dir = None
    
    storyVideo = []
    storyImage = []

    stories = story_response.get("stories") or []
    
    if isinstance(stories, list):
        for s in stories:
            tipo = s.get("media_type")
            url = s.get("source")
            
            if url:
                if tipo == "video":
                    storyVideo.append(url)
                else:
                    storyImage.append(url)

    print("\n" + "="*30)
    print(f"USUARIO: {args.username}")
    print(f"TOTAL HISTORIAS: {len(storyVideo) + len(storyImage)}")
    print("="*30)
    
    print(f"\n[storyImage] - {len(storyImage)} items:")
    for i, link in enumerate(storyImage, 1):
        print(f"  {i}. {link[:100]}...")

    print(f"\n[storyVideo] - {len(storyVideo)} items:")
    for i, link in enumerate(storyVideo, 1):
        print(f"  {i}. {link[:100]}...")

    for i, video in enumerate(storyVideo, 1):
        showInTerminal(video, used_proxy, output_dir, filename_prefix=f"video_{i}")

    for i, image in enumerate(storyImage, 1):
        showInTerminal(image, used_proxy, output_dir, filename_prefix=f"imagen_{i}")

if __name__ == "__main__":
    main()
