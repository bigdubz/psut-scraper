from playwright.sync_api import sync_playwright
from variables import USERID, PASSWORD
from pathlib import Path
import os
import socket
import threading


response_event = threading.Event()
request_event = threading.Event()
latest_request = None
latest_result = None
lock = threading.Lock()

TIMEOUT = 5

BASE_DIR = Path(__file__).resolve().parent
COOKIE_FILE = BASE_DIR / "cookies.txt"
USER_DATA_DIR = BASE_DIR / "chrome-data"

BROWSER_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36"
)


login_url = "https://portal.psut.edu.jo/"
regis_url = "https://portal.psut.edu.jo/Home/RegWebStudent?target=_blank"
regis_url_2 = "https://portal.psut.edu.jo:5050/StudentServices/StudentRegistration.aspx"


row_id_start = "ContentPlaceHolder1_gvRegistrationCoursesSchedule_lblGv"

course_number     = "CourseNo_"
course_name       = "CourseNameEn_"
course_hours      = "Hours_"
course_section    = "Sections_"
course_instructor = "InstructorEn_"
course_day        = "DayEn_"
course_startTime  = "StartTime_"
course_classroom  = "ClassRoomsEn_"
course_maxCap     = "MaxStNo_"
course_registered = "RegStNo_"

add_course_btn = "ContentPlaceHolder1_gvRegistrationCoursesSchedule_lbtnAddCourse_{number}"

tableRowCount = "ContentPlaceHolder1_gvRegistrationCoursesSchedule tr"

mon_wed = 3 
stt = 2

coursesIWant = ['31311', '12348', '12343']
coursesIFollow = []


sections = ['2', '1', '1']
sectionsIFollow = []


def notifyBot(message: str):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.connect(("127.0.0.1", 65432))
        s.sendall(message.encode())


def handle_bot(conn):
    global latest_request, latest_result

    try:
        data = conn.recv(1024).decode()

        with lock:
            latest_request = data
            latest_result = None

        request_event.set()

        if not response_event.wait(timeout=TIMEOUT):
            conn.sendall(b"Something went wrong, timeout hit")
            return

        with lock:
            response = latest_result or "ERROR: empty response"

        conn.sendall(response.encode())

    except Exception as e:
        try:
            conn.sendall(f"ERROR: {e}".encode())

        except:

            pass

    finally:
        response_event.clear()
        conn.close()


def start_request_server():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 65433))
    s.listen()

    while True:
        conn, _ = s.accept()
        handle_bot(conn)


def start_request_thread():
    threading.Thread(
        target=start_request_server,
        daemon=True
    ).start()


def should_run_headless() -> bool:
    configured = os.getenv("PSUT_HEADLESS")
    if configured is not None:
        return configured.strip().lower() in {"1", "true", "yes", "y"}

    return not bool(os.getenv("DISPLAY"))


def parse_bool(value: str) -> bool:
    return value.strip().lower() == "true"


def load_cookie_file():
    if not COOKIE_FILE.exists():
        return []

    cookies = []
    for line_number, raw_line in enumerate(COOKIE_FILE.read_text().splitlines(), start=1):
        line = raw_line.strip()
        http_only = False

        if not line or line.startswith("#") and not line.startswith("#HttpOnly_"):
            continue

        if line.startswith("#HttpOnly_"):
            http_only = True
            line = line.removeprefix("#HttpOnly_")

        parts = line.split("\t")
        if len(parts) != 7:
            notifyBot(f"skipping malformed cookie line {line_number} in {COOKIE_FILE.name}")
            continue

        domain, _, path, secure, expires, name, value = parts
        cookie = {
            "name": name,
            "value": value,
            "domain": domain,
            "path": path or "/",
            "httpOnly": http_only,
            "secure": parse_bool(secure),
            "sameSite": "Lax",
        }

        try:
            expires_at = int(expires)
        except ValueError:
            expires_at = 0

        if expires_at > 0:
            cookie["expires"] = expires_at

        cookies.append(cookie)

    return cookies


def new_portal_context(playwright):
    context = playwright.chromium.launch_persistent_context(
        user_data_dir=USER_DATA_DIR,
        headless=should_run_headless(),
        viewport={"width": 1366, "height": 768},
        screen={"width": 1366, "height": 768},
        locale="en-US",
        timezone_id="Asia/Amman",
        user_agent=BROWSER_USER_AGENT,
        java_script_enabled=True,
        ignore_https_errors=False,
        args=[
            "--disable-blink-features=AutomationControlled",
            "--disable-dev-shm-usage",
            "--no-first-run",
            "--no-default-browser-check",
            "--password-store=basic",
            "--use-mock-keychain",
        ],
    )

    context.add_init_script(
        """
        Object.defineProperty(navigator, 'webdriver', { get: () => undefined });
        Object.defineProperty(navigator, 'languages', { get: () => ['en-US', 'en'] });
        Object.defineProperty(navigator, 'plugins', { get: () => [1, 2, 3, 4, 5] });
        const originalQuery = window.navigator.permissions.query.bind(window.navigator.permissions);
        window.navigator.permissions.query = (parameters) => (
            parameters.name === 'notifications'
                ? Promise.resolve({ state: Notification.permission })
                : originalQuery(parameters)
        );
        """
    )

    cookies = load_cookie_file()
    if cookies:
        context.add_cookies(cookies)

    return context


def login(loginPage):
    loginPage.fill('input[id="UserID"]', USERID)
    loginPage.fill('input[id="loginPass"]', PASSWORD)
    loginPage.press('input[id="loginPass"]', 'Enter')
    loginPage.wait_for_timeout(1000)
    loginPage.goto(regis_url)
    loginPage.wait_for_timeout(1000)
    loginPage.goto(regis_url_2)
    loginPage.wait_for_timeout(1000)
    return loginPage


def searchForCourse(page, course_id) -> bool:
    course_input = page.locator("#ContentPlaceHolder1_TxtCourseNo")
    if not course_input.count():
        return False

    course_input.fill(course_id)

    # search button (ASP.NET postback)
    search_btn = page.locator("#ContentPlaceHolder1_btnSearch")
    if not search_btn.count():
        return False

    search_btn.click()
    return True


def search(page):
    for i, course in enumerate(coursesIWant):
        if not searchForCourse(page, course):
            continue

        page.wait_for_timeout(500)

        # table rows (skip header)
        rows = page.locator(f"#{tableRowCount}").count() - 1
        for i in range(rows):
            sec_cell = page.locator(f"#{row_id_start}{course_section}{i}")

            if not sec_cell.count():
                continue


            sec = sec_cell.text_content()
            if sec is not None:
                sec = sec.strip()

            if request_event.is_set():
                with lock:
                    global latest_result
                    latest_result = f"the service is working properly: section cell: {sec}"
                
                request_event.clear()
                response_event.set()

            add_btn = page.locator(f"a#{add_course_btn.format(number=i)}")
            if add_btn.count() and sec == sections[i]:
                notifyBot(f"registered for course with course id {course}")
                add_btn.click()
                page.wait_for_timeout(1000)

                coursesIWant.remove(course)
                break


    for ind, course in enumerate(coursesIFollow):
        section = sections[ind]

        if not searchForCourse(page, course):
            continue

        page.wait_for_timeout(500)

        rows = page.locator(f"#{tableRowCount}").count() - 1
        for i in range(rows):
            sec_cell = page.locator(f"#{row_id_start}{course_section}{i}")

            if not sec_cell.count():
                continue

            sec = sec_cell.text_content()
            if sec is not None:
                sec = sec.strip()

            add_btn = page.locator(f"a#{add_course_btn.format(number=i)}")
            if sec == section and add_btn.count():
                notifyBot(f"{course} has an empty spot!")
                pass # send signal to bot to send me a message


    # refresh state safely
    page.reload(wait_until="domcontentloaded")


def main():
    start_request_thread()
    notifyBot("Started")
    with sync_playwright() as p:
        while True:
            context = None
            try:
                context = new_portal_context(p)
                page = context.new_page()

                page.goto(login_url)
                page = login(page)
                page.wait_for_timeout(3000)

                lang_btn = page.locator("#lbtnLanguage")
                if lang_btn.count():
                    lang_btn.click()

                page.wait_for_timeout(2000)

                while coursesIWant:
                    search(page)

            except Exception as e:
                notifyBot(f"something failed, resetting...\n{e}")

            finally:
                try:
                    if context:
                        context.close()
                except:
                    pass


if __name__ == "__main__":
    main()
