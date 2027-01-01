// I-LMS interface chrome: bilingual (English / Persian) UI strings plus theme
// handling. This script loads FIRST, before every other frontend script, so
// `t()` is available to all of them. Translation keys are the exact English
// source strings; the Persian dictionary maps them to Persian text. Unknown
// keys fall back to the English source, so a missing translation can never
// break rendering. Placeholders use {name} tokens replaced from `vars`.

const UI_LANGUAGE_STORAGE_KEY = 'lms-ui-language';
const UI_THEME_STORAGE_KEY = 'lms-ui-theme';
const UI_PALETTE_STORAGE_KEY = 'lms-ui-palette';
const UI_PALETTES = ['forest', 'ocean', 'plum', 'clay', 'slate'];

const PERSIAN_UI_STRINGS = {
  "Color palette": "پالت رنگی",
  "Forest": "جنگل",
  "Ocean": "اقیانوس",
  "Plum": "آلو",
  "Clay": "سفال",
  "Slate": "سنگی",
  "Latest messages": "آخرین پیام‌ها",
  "Ask about this lesson": "درباره این درس بپرسید",
  "Explain in simpler terms": "ساده‌تر توضیح بده",
  "Show a worked example": "یک مثال حل‌شده نشان بده",
  "Choose a PDF to start your first course.": "برای شروع اولین دوره یک فایل PDF انتخاب کنید.",
  "Sending…": "در حال ارسال…",
  "Study assistant": "دستیار مطالعه",
  "Resize sidebar": "تغییر اندازه نوار کناری",
  "Resize study assistant": "تغییر اندازه دستیار مطالعه",
  "Show navigation": "نمایش فهرست اصلی",
  "Show course outline": "نمایش فهرست دوره",
  "Navigation": "ناوبری",
  "Ask for help": "درخواست راهنمایی",
  "Start with $ and a space to ask about your lessons, tests, and learning history.": "برای پرسش درباره درس‌ها، آزمون‌ها و سابقه یادگیری، پیام را با $ و یک فاصله شروع کنید.",
  "Start with $ to ask about your learning history, or use $3 to refer to atom 3.": "برای پرسش درباره سابقه یادگیری، پیام را با $ شروع کنید یا برای اشاره به اتم ۳ از $3 استفاده کنید.",
  "Consult these additional resources for a better understanding of this topic:": "برای درک بهتر این موضوع می‌توانید به منابع تکمیلی زیر مراجعه کنید:",
  "Discover books and articles related to your course, including ideas for further study.": "کتاب‌ها و مقاله‌های مرتبط با دوره و ایده‌هایی برای ادامه یادگیری را پیدا کنید.",
  "Course and topic titles are used to search public catalogs.": "عنوان دوره و موضوعات آن برای جست‌وجو در فهرست‌های عمومی استفاده می‌شوند.",
  "Search again": "جست‌وجوی دوباره",
  "Rework": "جست‌وجوی مجدد",
  "Rework resources? The previous discovered resources will be replaced. Resources already added to the knowledge graph will be kept.": "منابع دوباره جست‌وجو شوند؟ منابع یافت‌شده قبلی جایگزین خواهند شد. منابعی که قبلاً به گراف دانش اضافه شده‌اند باقی می‌مانند.",
  "Could not rework resources. The previous results were kept.": "جست‌وجوی مجدد منابع انجام نشد. نتایج قبلی حفظ شدند.",
  "Searching for resources…": "در حال جست‌وجوی منابع…",
  "Related atom": "اتم مرتبط",
  "Choose an atom": "یک اتم انتخاب کنید",
  "Add to knowledge graph": "افزودن به گراف دانش",
  "Added to the knowledge graph.": "به گراف دانش اضافه شد.",
  "Already added to this atom.": "قبلاً به این اتم اضافه شده است.",
  "Could not add this resource. Please try again.": "افزودن این منبع ممکن نشد. دوباره تلاش کنید.",
  "No resources were found. Try again later.": "منبعی پیدا نشد. بعداً دوباره تلاش کنید.",
  "The agent overview is unavailable; these are the public search results.": "توضیح دستیار در دسترس نیست؛ این‌ها نتایج جست‌وجوی عمومی هستند.",
  "Could not search for resources. Please try again.": "جست‌وجوی منابع انجام نشد. دوباره تلاش کنید.",
  "Book": "کتاب",
  "Article": "مقاله",
  "Similar level": "سطح مشابه",
  "More advanced": "پیشرفته‌تر",
  // ── App shell ─────────────────────────────────────────────────────────────
  "I-LMS · AI Learning Platform": "I-LMS · پلتفرم یادگیری هوشمند",
  "AI Learning Workspace": "فضای یادگیری هوشمند",
  "Workspace": "فضای کار",
  "Files": "فایل‌ها",
  "Graph": "گراف",
  "Roadmap": "نقشه راه",
  "Ready": "آماده",
  "New chat": "گفت‌وگوی جدید",
  "New file upload": "بارگذاری فایل جدید",
  "Recent chats": "گفت‌وگوهای اخیر",
  "Delete chat: {title}": "حذف گفت‌وگو: {title}",
  "Delete chat": "حذف گفت‌وگو",
  "Delete this chat from this browser? Uploaded files and course progress will be kept.": "این گفت‌وگو از این مرورگر حذف شود؟ فایل‌های بارگذاری‌شده و پیشرفت دوره حفظ می‌شوند.",
  "Wait for this chat’s current activity to finish before deleting it.": "پیش از حذف گفت‌وگو، منتظر بمانید فعالیت فعلی آن پایان یابد.",
  "Chats and messages are saved in this browser.": "گفت‌وگوها و پیام‌ها در همین مرورگر ذخیره می‌شوند.",
  "Switch interface language": "تغییر زبان رابط کاربری",
  "Toggle theme": "تغییر تم",

  // ── Panels ───────────────────────────────────────────────────────────────
  "Course roadmap": "نقشه راه دوره",
  "Choose a document to see its atoms.": "برای دیدن اتم‌ها یک سند انتخاب کنید.",
  "Knowledge graph": "گراف دانش",
  "Select a processed document to inspect its topics and prerequisites.": "یک سند پردازش‌شده انتخاب کنید تا موضوعات و پیش‌نیازهایش را ببینید.",
  "The selected document’s graph will appear here.": "گرافِ سند انتخاب‌شده اینجا نمایش داده می‌شود.",
  "Uploads and downloadable results": "فایل‌های بارگذاری‌شده و نتایج قابل دانلود",
  "{count} files": "{count} فایل",
  "0 files": "۰ فایل",
  "Files you upload will appear here.": "فایل‌هایی که بارگذاری می‌کنید اینجا ظاهر می‌شوند.",

  // ── Agent chat ───────────────────────────────────────────────────────────
  "Course": "دوره",
  "No course progress yet.": "هنوز پیشرفتی در دوره ثبت نشده است.",
  "Follow the roadmap for lessons and tests. Use chat when you need help.": "درس‌ها و آزمون‌ها را از نقشه راه دنبال کنید؛ هر وقت کمک خواستید از گفت‌وگو استفاده کنید.",
  "Need help? Open chat": "کمک می‌خواهید؟ گفت‌وگو را باز کنید",
  "Close chat": "بستن گفت‌وگو",
  "Document": "سند",
  "Choose a document": "انتخاب سند",
  "Ask the agent to explain a topic…": "از ایجنت بخواهید موضوعی را توضیح دهد…",
  "Send": "ارسال",
  "Message for the agent": "پیام برای ایجنت",
  "Document for agent chat": "سند گفت‌وگوی ایجنت",
  "Select a processed document, then send a question.": "یک سند پردازش‌شده انتخاب کنید، بعد پرسش خود را بفرستید.",
  "Ask a question about this document.": "درباره این سند پرسشی بپرسید.",
  "Prompt sent · Waiting for a reply…": "پیام ارسال شد · در انتظار پاسخ…",
  "The agent request failed.": "درخواست از ایجنت ناموفق بود.",
  "The agent returned an empty response.": "ایجنت پاسخ خالی برگرداند.",
  "Could not get an answer: {message}": "پاسخی دریافت نشد: {message}",
  "Could not save chat history: {message}": "تاریخچه گفت‌وگو ذخیره نشد: {message}",

  // ── Learning start ───────────────────────────────────────────────────────
  "Do you already know anything about this course?": "از قبل چیزی درباره این دوره می‌دانید؟",
  "Tell us where to begin. If you know some of it, take a short opening quiz. If it is new to you, skip the quiz and start learning.": "بگویید از کجا شروع کنیم. اگر بخشی از مطالب را می‌دانید، یک آزمون کوتاه آغازین بدهید؛ اگر برایتان تازه است، آزمون را رد کنید و مستقیم یادگیری را شروع کنید.",
  "I know some of it · Take the first quiz": "بخشی از آن را می‌دانم · آزمون آغازین بده",
  "I’m new to this · Skip the first quiz": "تازه‌کارم · آزمون آغازین را رد کن",

  // ── Atom navigation ──────────────────────────────────────────────────────
  "Course atoms": "اتم‌های دوره",
  "Course atom navigation": "ناوبری اتم‌های دوره",
  "All course atoms": "همه اتم‌های دوره",
  "Full list": "فهرست کامل",
  "Back to atoms": "بازگشت به اتم‌ها",
  "Course progress · Onboarding": "پیشرفت دوره · آشناسازی",
  "Atom {index} of {count}": "اتم {index} از {count}",
  "Onboarding": "آشناسازی",
  "Back to current atom": "بازگشت به اتم فعلی",
  "Show more": "نمایش بیشتر",
  "Show less": "نمایش کمتر",
  "Open this atom": "باز کردن این اتم",
  "Return to this atom": "بازگشت به این اتم",
  "No learning objective is available.": "هدف یادگیری‌ای در دسترس نیست.",
  "Status": "وضعیت",
  "Topic": "موضوع",
  "Type": "نوع",
  "Estimated time": "زمان تخمینی",
  "Estimated time: {minutes} min": "زمان تخمینی: {minutes} دقیقه",
  "{minutes} min": "{minutes} دقیقه",
  "Difficulty": "سختی",
  "Difficulty: {difficulty}": "سختی: {difficulty}",
  "Attempts": "تلاش‌ها",
  "Score": "نمره",
  "Prerequisites": "پیش‌نیازها",
  "Prerequisites: {list}": "پیش‌نیازها: {list}",
  "Leads to": "منجر به",
  "Source chunks": "قطعات متن مبنا",
  "Source chunks: {list}": "قطعات متن مبنا: {list}",
  "Common misconceptions": "برداشت‌های نادرست رایج",
  "None listed": "موردی ذکر نشده",
  "Type: {type}": "نوع: {type}",

  // ── Upload panel ─────────────────────────────────────────────────────────
  "Upload a file": "بارگذاری فایل",
  "Turn a PDF textbook or lecture notes into a structured course with lessons, tests, and a knowledge graph.": "کتاب درسی یا جزوه‌ای به‌صورت PDF را به دوره‌ای ساختارمند با درس‌ها، آزمون‌ها و گراف دانش تبدیل کنید.",
  "PDF textbook or lecture notes": "کتاب درسی یا جزوه (PDF)",
  "Choose a PDF": "انتخاب PDF",
  "or drop it here": "یا آن را اینجا رها کنید",
  "PDF files up to 20 MB": "فایل‌های PDF تا ۲۰ مگابایت",
  "Document type": "نوع سند",
  "Textbook": "کتاب درسی",
  "Lecture notes": "جزوه",
  "Output": "خروجی",
  "Linear reading path": "مسیر مطالعه خطی",
  "Course name": "نام دوره",
  "e.g. Computer Networks": "مثلاً شبکه‌های کامپیوتری",
  "Build knowledge graph": "ساخت گراف دانش",
  "Build reading path": "ساخت مسیر مطالعه",
  "Import an existing graph": "درون‌ریزی گراف موجود",
  "CSV, JSON, or GraphML · up to 20 MB": "CSV، JSON یا GraphML · تا ۲۰ مگابایت",
  "Preparing upload": "آماده‌سازی بارگذاری",
  "Graph processing progress": "پیشرفت پردازش گراف",
  "Waiting to start.": "در انتظار شروع.",
  "The graph is stored in Neo4j; reading paths are downloaded as CSV.": "گراف در Neo4j ذخیره می‌شود؛ مسیر مطالعه به‌صورت CSV دانلود می‌شود.",
  "Checking storage…": "در حال بررسی ذخیره‌سازی…",
  "Storage + Neo4j connected": "ذخیره‌سازی و Neo4j متصل است",
  "Storage not ready: {message}": "ذخیره‌سازی آماده نیست: {message}",
  "Storage check timed out after 15 seconds.": "بررسی ذخیره‌سازی پس از ۱۵ ثانیه بی‌پاسخ ماند.",
  "Storage check failed.": "بررسی ذخیره‌سازی ناموفق بود.",

  // ── Graph view ───────────────────────────────────────────────────────────
  "Choose a processed document in the agent chat first.": "ابتدا در گفت‌وگو یک سند پردازش‌شده انتخاب کنید.",
  "Choose a processed document first.": "ابتدا یک سند پردازش‌شده انتخاب کنید.",
  "Preparing topic names…": "در حال آماده‌سازی نام موضوعات…",
  "Loading graph topics…": "در حال بارگذاری موضوعات گراف…",
  "Retry": "تلاش دوباره",
  "The graph could not be loaded.": "گراف بارگذاری نشد.",
  "The graph request failed.": "درخواست گراف ناموفق بود.",
  "Select a processed document to inspect its topics.": "یک سند پردازش‌شده انتخاب کنید تا موضوعاتش را ببینید.",
  "The graph response did not contain any topics.": "پاسخ گراف هیچ موضوعی نداشت.",
  "Graph is not available yet.": "گراف هنوز در دسترس نیست.",
  "Back to topic names": "بازگشت به فهرست موضوعات",
  "Open this atom in the course": "باز کردن این اتم در دوره",
  "Untitled topic": "موضوع بی‌نام",
  "This atom is not needed": "این اتم لازم نیست",
  "Outside the learner’s requested scope.": "خارج از محدوده درخواستی فراگیر.",
  "Prerequisite links": "پیوندهای پیش‌نیازی",
  "{title} · {count} related links": "{title} · {count} پیوند مرتبط",
  "{course} · {topicCount} topics · {linkCount} prerequisite links": "{course} · {topicCount} موضوع · {linkCount} پیوند پیش‌نیازی",
  "{course} · {topicCount} topics · Select a topic for full details": "{course} · {topicCount} موضوع · برای جزئیات کامل یک موضوع را انتخاب کنید",
  "The full graph could not be loaded.": "گراف کامل بارگذاری نشد.",

  // ── Roadmap ──────────────────────────────────────────────────────────────
  "Loading topic names in the background…": "نام موضوعات در پس‌زمینه بارگذاری می‌شود…",
  "Loading atom names…": "در حال بارگذاری نام اتم‌ها…",
  "{count} topics · Select a topic to load lessons and progress": "{count} موضوع · برای بارگذاری درس‌ها و پیشرفت، یک موضوع را انتخاب کنید",
  "Open full course": "باز کردن دوره کامل",
  "Preparing the atom list…": "در حال آماده‌سازی فهرست اتم‌ها…",
  "Practice questions": "پرسش‌های تمرینی",
  "Practice questions · {count} questions": "پرسش‌های تمرینی · {count} پرسش",
  "Unit test": "آزمون واحد",
  "Score at least 70% to complete this unit and unlock the next one.": "برای تکمیل این واحد و باز شدن واحد بعدی، دست‌کم ۷۰٪ امتیاز کسب کنید.",
  "Proceed to the next lesson": "رفتن به درس بعدی",
  "No next lesson is available yet. Check your course progress.": "درس بعدی هنوز در دسترس نیست. پیشرفت دوره را بررسی کنید.",
  "Last unit test score: {score}%": "آخرین نمره آزمون واحد: {score}٪",
  "Start unit test": "شروع آزمون واحد",
  "Select the unit again and ask to start its test.": "واحد را دوباره انتخاب کنید و درخواست شروع آزمون آن را بدهید.",
  "Submit unit test": "ثبت آزمون واحد",
  "The atom list could not be preloaded: {message}": "فهرست اتم‌ها پیش‌بارگذاری نشد: {message}",
  "Retry loading atoms": "تلاش دوباره برای بارگذاری اتم‌ها",
  "Loading full course…": "در حال بارگذاری دوره کامل…",
  "Loading your course atoms…": "در حال بارگذاری اتم‌های دوره شما…",
  "Choose a processed document to see its atoms.": "برای دیدن اتم‌ها، یک سند پردازش‌شده انتخاب کنید.",
  "The roadmap could not be loaded.": "نقشه راه بارگذاری نشد.",
  "Tell the agent about your goals to build a personalized roadmap.": "درباره اهدافتان به ایجنت بگویید تا نقشه راه شخصی شما ساخته شود.",
  "Chapter {index} of {count} · {done}/{total} atoms complete": "فصل {index} از {count} · {done}/{total} اتم کامل شد",
  "All chapters complete · {done}/{total} atoms": "همه فصل‌ها کامل شد · {done}/{total} اتم",
  " · {count} skipped for your goals": " · {count} مورد برای اهداف شما نادیده گرفته شد",
  "Chapter {index} · {title}": "فصل {index} · {title}",
  " · chapter quiz due": " · آزمون فصل مانده است",
  " · locked": " · قفل",
  "Unit {order} · {title}": "واحد {order} · {title}",
  " · plan may be stale": " · ممکن است طرح درسی قدیمی باشد",
  "{done}/{total} atoms complete": "{done}/{total} اتم کامل شد",
  "not started": "شروع نشده",
  "complete": "کامل شد",
  "needs review": "نیازمند مرور",
  "in progress": "در جریان",
  "not needed": "لازم نیست",
  "Brief": "مختصر",
  "Standard": "استاندارد",
  "Deep": "عمیق",
  "{count} concept": "{count} مفهوم",
  "{count} concepts": "{count} مفهوم",
  " · complete": " · کامل شد",

  // ── Course notifications ──────────────────────────────────────────────
  "Course window is ready for {name}.": "پنجره دوره برای {name} آماده است.",
  "your course": "دوره شما",
  "Full graph list is ready ({count} topics).": "فهرست کامل گراف آماده شد ({count} موضوع).",
  "Roadmap is ready ({count} atoms).": "نقشه راه آماده شد ({count} اتم).",
  "Course setup could not finish: {message}": "راه‌اندازی دوره کامل نشد: {message}",
  "Course window is ready. Your goal-based roadmap is built from your onboarding answers.": "پنجره دوره آماده است. نقشه راهِ مبتنی بر اهدافتان از پاسخ‌های آشناسازی ساخته شده است.",
  "Course window is ready. Answer the onboarding questions to build your goal-based roadmap.": "پنجره دوره آماده است. برای ساخت نقشه راه مبتنی بر اهداف، به پرسش‌های آشناسازی پاسخ دهید.",
  "Course window, graph list, and roadmap are ready. Choose whether you know some of this material to begin.": "پنجره دوره، فهرست گراف و نقشه راه آماده‌اند. برای شروع مشخص کنید چقدر از این مطالب می‌دانید.",
  "Learning scope updated: {included} atoms included; {excluded} marked outside your scope.": "محدوده یادگیری به‌روز شد: {included} اتم وارد شد؛ {excluded} اتم خارج از محدوده شما علامت خورد.",
  "Opening quiz complete. Preparing your onboarding questions.": "آزمون آغازین کامل شد؛ پرسش‌های آشناسازی آماده می‌شوند.",
  "You chose to skip the opening quiz. The course is starting.": "آزمون آغازین را رد کردید؛ دوره شروع می‌شود.",
  "Could not start the course: {message}": "شروع دوره ممکن نشد: {message}",
  "Please complete onboarding before starting the course atoms.": "پیش از شروع اتم‌های دوره، آشناسازی را کامل کنید.",

  // ── Onboarding ────────────────────────────────────────────────────────────
  "Onboarding · shape your course": "آشناسازی · دوره‌تان را شکل دهید",
  "Answer up to four questions to shape your roadmap, or finish whenever you are ready.": "برای شکل دادن نقشه راه، حداکثر به چهار پرسش پاسخ دهید؛ هر وقت آماده بودید، آن را پایان دهید.",
  "Preparing the first question…": "در حال آماده‌سازی نخستین پرسش…",
  "Starting onboarding…": "شروع آشناسازی…",
  "Retry onboarding": "تلاش دوباره برای آشناسازی",
  "Type your answer…": "پاسخ خود را بنویسید…",
  "Send answer": "ارسال پاسخ",
  "Finish and build my roadmap": "پایان و ساخت نقشه راه من",

  // ── Quizzes and tests ────────────────────────────────────────────────────
  "Quiz unavailable": "آزمون در دسترس نیست",
  "Results · {score}%": "نتایج · {score}%",
  "Question {index} of {count}": "پرسش {index} از {count}",
  "Preparing questions from the full document…": "در حال آماده‌سازی پرسش‌ها از کل سند…",
  "You scored {score}%": "نمره شما {score}% شد",
  "Your answer: {selected} · Expected idea: {answer}": "پاسخ شما: {selected} · ایده موردانتظار: {answer}",
  "Your answer: {selected} · Correct answer: {answer}": "پاسخ شما: {selected} · پاسخ درست: {answer}",
  "Your answer: {selected} · Correct: {answer}": "پاسخ شما: {selected} · درست: {answer}",
  "Download {name}": "دانلود {name}",
  "Return to the course": "بازگشت به دوره",
  "Continue to the atoms": "ادامه به اتم‌ها",
  "Explain your answer…": "پاسخ خود را توضیح دهید…",
  "Your answer": "پاسخ شما",
  "Question history": "تاریخچه پرسش‌ها",
  "Review questions and answers from this course.": "پرسش‌ها و پاسخ‌های این دوره را مرور کنید.",
  "Loading questions…": "در حال بارگذاری پرسش‌ها…",
  "No recorded questions yet.": "هنوز پرسشی ثبت نشده است.",
  "Could not load question history: {message}": "بارگذاری تاریخچه پرسش‌ها ممکن نشد: {message}",
  "Correct answer": "پاسخ درست",
  "Expected answer": "پاسخ مورد انتظار",
  "Not answered yet": "هنوز پاسخ داده نشده است",
  "Not available": "در دسترس نیست",
  "Feedback": "بازخورد",
  "Opening quiz": "آزمون آغازین",
  "Final quiz": "آزمون پایانی",
  "Practice test": "آزمون تمرینی",
  "Chapter quiz": "آزمون فصل",
  "Placement test": "آزمون تعیین سطح",
  "Assistant chat": "گفت‌وگو با دستیار",
  "Course setup": "راه‌اندازی دوره",
  "Write your explanation…": "توضیح خود را بنویسید…",
  "Answer to question {index}": "پاسخ به پرسش {index}",
  "Previous": "قبلی",
  "Next": "بعدی",
  "Finish quiz": "پایان آزمون",
  "Reviewing…": "در حال بررسی…",
  "Opening quiz is ready. Finish it to start the course.": "آزمون آغازین آماده است. برای شروع دوره آن را کامل کنید.",
  "The quiz request failed.": "درخواست آزمون ناموفق بود.",
  "The roadmap request failed.": "درخواست نقشه راه ناموفق بود.",
  "Write your answer…": "پاسخ خود را بنویسید…",
  "Chapter {index} quiz · {count} questions": "آزمون فصل {index} · {count} پرسش",
  "From the book": "از خودِ کتاب",
  "Generated from the book text": "تولیدشده از متن کتاب",
  "Submit chapter quiz": "ثبت آزمون فصل",
  "Chapter {index} complete. Pass the chapter quiz to unlock the next chapter.": "فصل {index} کامل شد. برای باز شدن فصل بعد، آزمون فصل را پاس کنید.",
  "Start chapter quiz": "شروع آزمون فصل",
  "Start the first unit of the next chapter": "شروع اولین واحد فصل بعد",
  "Chapter quiz score: {score}%": "نمره آزمون فصل: {score}%",
  "Score at least 80% to unlock the next chapter.": "برای باز شدن فصل بعد دست‌کم ۸۰٪ بگیرید.",
  "Score at least 80% to complete this atom. Review the explanation and retest.": "برای کامل شدن این اتم دست‌کم ۸۰٪ بگیرید. توضیح را مرور کنید و دوباره آزمون بدهید.",
  "Start chapter {index}: {title}": "شروع فصل {index}: {title}",
  "Atom test · {count} questions": "آزمون اتم · {count} پرسش",
  "Teaching coverage is unverified for: {atoms}": "پوشش آموزشی برای این موارد تأیید نشده است: {atoms}",
  "No verified instructional source is available for this unit.": "منبع آموزشی قابل تأیید برای این بخش در دسترس نیست.",
  "The lesson cites a page that was not supplied in the source passages.": "این درس به صفحه‌ای ارجاع داده است که در متن‌های منبع ارائه‌شده وجود ندارد.",
  "The lesson does not explain the learning objective for: {atoms}": "این درس هدف یادگیری را برای این موارد توضیح نمی‌دهد: {atoms}",
  "The lesson's explanation is not supported by the supplied source passages for: {atoms}": "توضیح این درس برای این موارد توسط متن‌های منبع پشتیبانی نمی‌شود: {atoms}",
  "The semantic verification service is unavailable. Please retry.": "سرویس بررسی معنایی در دسترس نیست. لطفاً دوباره تلاش کنید.",
  "The semantic verifier returned an invalid response. Please retry.": "بررسی‌کننده معنایی پاسخ نامعتبری برگرداند. لطفاً دوباره تلاش کنید.",
  "The lesson could not be parsed into a structured lesson. Rework this unit.": "این درس به شکل ساختاریافته قابل پردازش نبود. این بخش را دوباره تولید کنید.",
  "Submit test": "ثبت آزمون",
  "Submit topic answer": "ثبت پاسخ موضوع",
  "Submit placement test": "ثبت آزمون تعیین سطح",
  "Take chapter test": "شرکت در آزمون فصل",
  "Check known topics one by one": "بررسی موضوعات دانسته‌شده، یکی‌یکی",
  "Check next topic": "بررسی موضوع بعدی",
  "Take final quiz": "شرکت در آزمون پایانی",
  "Download final-quiz.md": "دانلود final-quiz.md",
  "Test attempt {index} · Score: {score}%": "تلاش {index} · نمره: {score}%",

  // ── Socratic flow ────────────────────────────────────────────────────────
  "Socratic learning · Question {index} of {count}": "یادگیری سقراطی · پرسش {index} از {count}",
  "Explain your thinking. Your tutor will ask a follow-up, then score your understanding.": "استدلال خود را توضیح دهید. مدرس یک پرسش پیگیرانه می‌پرسد و سپس فهم شما را ارزیابی می‌کند.",
  "Tutor · Question {index}": "مدرس · پرسش {index}",
  "You": "شما",
  "Tutor · Follow-up": "مدرس · پیگیری",
  "You · Reflection": "شما · بازاندیشی",
  "Score · {score}%": "نمره · {score}%",
  "You · Your previous answer": "شما · پاسخ پیشین شما",
  "Tutor · Feedback": "مدرس · بازخورد",
  "Thanks for sharing your reasoning.": "ممنون که استدلالتان را گفتید.",
  "Tutor · Follow-up question": "مدرس · پرسش پیگیری",
  "What evidence supports your answer?": "چه شواهدی از پاسخ شما پشتیبانی می‌کند؟",
  "Tutor · Question": "مدرس · پرسش",
  "Explain this idea in your own words.": "این ایده را با کلمات خودتان توضیح دهید.",
  "Your Socratic answer": "پاسخ سقراطی شما",
  "Switch to standard test": "تغییر به آزمون استاندارد",
  "Finish Socratic assessment": "پایان ارزیابی سقراطی",
  "Continue": "ادامه",

  // ── Unit course view ─────────────────────────────────────────────────────
  "Chapter {chapter} · Unit {unit} of {count} · {status}": "فصل {chapter} · واحد {unit} از {count} · {status}",
  "Optional enrichment": "تقویتی اختیاری",
  "This teaching plan may be out of date; your progress is preserved.": "این طرح آموزشی ممکن است قدیمی باشد؛ پیشرفت شما حفظ شده است.",
  "Teaching units: {units}/{total} completed · Learning atoms: {atoms}/{atomTotal} mastered": "واحدهای آموزشی: {units} از {total} کامل شد · اتم‌های یادگیری: {atoms} از {atomTotal} فراگرفته شد",
  "Concepts in this unit": "مفاهیم این واحد",
  "Teach this unit": "آموزش این واحد",
  "Teach this atom": "آموزش این اتم",
  "Rework · explain again": "تدریس مجدد · توضیح دوباره",
  "Standard test": "آزمون استاندارد",
  "Retake standard test": "آزمون استاندارد مجدد",
  "Socratic test": "آزمون سقراطی",
  "Explain this concept more": "توضیح بیشتر این مفهوم",
  "Start interactive lesson": "شروع درس تعاملی",
  "Teaching language": "زبان تدریس",
  "Next atom: {title}": "اتم بعدی: {title}",

  // ── Placement ────────────────────────────────────────────────────────────
  "Check what you already know": "بررسی دانسته‌های پیشین",
  "Placement is available for material you said you already know during onboarding.": "برای مطالبی که در آشناسازی گفته‌اید از قبل می‌دانید، آزمون تعیین سطح در دسترس است.",
  "Chapter test: {score}%. Check each topic to find what to study.": "آزمون فصل: {score}%. هر موضوع را بررسی کنید تا معلوم شود چه چیزی باید بخوانید.",
  "Topic check: {title}": "بررسی موضوع: {title}",
  "Study and pass the regular test for “{title}” before the next topic check.": "پیش از بررسی موضوع بعد، درس «{title}» را بخوانید و آزمون معمول آن را پاس کنید.",
  "Chapter test: {score}%. Continue studying this chapter.": "آزمون فصل: {score}%. مطالعه این فصل را ادامه دهید.",
  "Placement complete. This chapter is complete and the next chapter is unlocked.": "تعیین سطح کامل شد. این فصل کامل است و فصل بعد باز شده است.",

  // ── Main course view ──────────────────────────────────────────────────────
  "No atoms are available in this graph.": "اتمی در این گراف در دسترس نیست.",
  "Working on your course…": "در حال کار روی دوره شما…",
  "Your tutor is thinking…": "مدرس در حال اندیشیدن…",
  "Starting your course…": "در حال شروع دوره شما…",
  "Loading the course atoms…": "در حال بارگذاری اتم‌های دوره…",
  "Chapter {chapter} · Atom {atom} of {count} · {status}": "فصل {chapter} · اتم {atom} از {count} · {status}",
  "Stages 2–3 · Atom {atom} of {count} · {status}": "مرحله ۲–۳ · اتم {atom} از {count} · {status}",
  "Your plan focuses on: {goals}": "طرح شما روی این‌ها متمرکز است: {goals}",
  "Skipped {count} atoms that do not serve your goals: {titles}": "{count} اتم که به اهداف شما کمک نمی‌کرد نادیده گرفته شد: {titles}",
  "Finish the previous chapter’s quiz to unlock this chapter.": "برای باز شدن این فصل، آزمون فصل پیشین را کامل کنید.",
  "Complete the previous teaching unit before starting this unit.": "پیش از شروع این واحد، واحد آموزشی قبلی را کامل کنید.",
  "Build teaching plan": "ساخت طرح آموزشی",
  "Final quiz complete. Your final-quiz.md is available below.": "آزمون پایانی کامل شد. فایل final-quiz.md در پایین در دسترس است.",
  "All atoms complete. Take the final agent quiz.": "همه اتم‌ها کامل شد. آزمون پایانی ایجنت را بدهید.",

  // ── Lesson rendering ─────────────────────────────────────────────────────
  "Lesson": "درس",
  "Explanation": "توضیح",
  "Section": "بخش",
  "Examples": "مثال‌ها",
  "Worked examples": "مثال‌های حل‌شده",
  "Common mistakes": "خطاهای رایج",
  "Summary": "خلاصه",
  "Key takeaways": "نکات کلیدی",
  "Extra explanation": "توضیح تکمیلی",
  "Key points": "نکات مهم",
  "Example: {example}": "مثال: {example}",
  "Practice: {practice}": "تمرین: {practice}",
  "Answer: {answer}": "پاسخ: {answer}",
  "Teaches: {atoms}": "آموزش: {atoms}",
  "Sources: {refs}": "منابع: {refs}",
  "Page {page}": "صفحه {page}",

  // ── Interactive lessons (English branch) ──────────────────────────────────
  "Pending submission storage is unavailable.": "ذخیره‌سازی پاسخ در انتظار در دسترس نیست.",
  "A previous submission has an unknown outcome. Retry it or explicitly discard it before continuing.": "سرنوشت یک ارسال قبلی نامشخص است. پیش از ادامه، آن را دوباره ارسال یا صریحاً حذف کنید.",
  "Retry pending submission": "ارسال دوباره پاسخ در انتظار",
  "Discard pending submission": "حذف پاسخ در انتظار",
  "Write your answer or question": "پاسخ یا پرسش خود را بنویسید",
  "Submit answer": "ارسال پاسخ",
  "Ask for clarification": "درخواست توضیح بیشتر",
  "Interactive lesson complete. Take the concept test next.": "درس تعاملی کامل شد. اکنون آزمون مفهوم را بدهید.",
  "Interactive lesson complete. You can continue to the next topic.": "درس تعاملی کامل شد. می‌توانید به موضوع بعدی بروید.",
  "Reload the lesson before continuing.": "پیش از ادامه، درس را دوباره بارگذاری کنید.",
  "A previous submission is pending. Retry it or explicitly discard it before starting another.": "یک ارسال قبلی در انتظار است. پیش از ارسال جدید، آن را دوباره ارسال یا حذف کنید.",
  "The pending submission is no longer available. Reload the lesson.": "ارسال در انتظار دیگر موجود نیست؛ درس را دوباره بارگذاری کنید.",
  "Interactive submissions require browser Web Locks for safe retry across tabs.": "ارسال‌های تعاملی برای تلاش مجدد امن میان تب‌ها به Web Locks مرورگر نیاز دارند.",

  // ── Uploads and processing ───────────────────────────────────────────────
  "Choose a PDF file smaller than 20 MB.": "یک فایل PDF کوچک‌تر از ۲۰ مگابایت انتخاب کنید.",
  "Graph files must be smaller than 20 MB.": "فایل گراف باید کوچک‌تر از ۲۰ مگابایت باشد.",
  "Importing graph…": "در حال درون‌ریزی گراف…",
  "Validating the graph and publishing it to Neo4j…": "در حال اعتبارسنجی گراف و انتشار آن در Neo4j…",
  "The running server does not have the graph import route yet. Restart the LMS backend, then try again.": "سرورِ در حال اجرا هنوز مسیر درون‌ریزی گراف را ندارد. بک‌اند LMS را دوباره راه‌اندازی کنید و مجدد تلاش کنید.",
  "The server returned an unexpected response ({status}).": "سرور پاسخ غیرمنتظره‌ای داد ({status}).",
  "The graph import failed.": "درون‌ریزی گراف ناموفق بود.",
  "Graph imported": "گراف درون‌ریزی شد",
  "Imported {nodes} nodes and {edges} edges.": "{nodes} گره و {edges} یال درون‌ریزی شد.",
  " Removed {count} cycle-forming link.": " {count} پیوند چرخه‌ساز حذف شد.",
  " Removed {count} cycle-forming links.": " {count} پیوند چرخه‌ساز حذف شد.",
  " The graph is ready in the agent, quiz, and graph view.": " گراف در ایجنت، آزمون و نمای گراف آماده است.",
  "Could not save the uploaded PDF.": "ذخیره PDF بارگذاری‌شده ممکن نشد.",
  "Could not save {name}: {message}": "ذخیره {name} ممکن نشد: {message}",
  "Could not retain {name} on the server: {message}": "نگه‌داشتن {name} روی سرور ممکن نشد: {message}",
  "Ready to process": "آماده پردازش",
  "Processing": "در حال پردازش",
  "Uploading PDF": "بارگذاری PDF",
  "Sending the PDF to the server.": "ارسال PDF به سرور.",
  "Uploading PDF: {loaded} of {total}.": "بارگذاری PDF: {loaded} از {total}.",
  "Enter a course name before processing.": "پیش از پردازش، نام دوره را وارد کنید.",
  "The storage is not ready yet — fix the status message above before building the {mode}.": "ذخیره‌سازی هنوز آماده نیست — پیش از ساخت {mode}، پیام وضعیت بالا را برطرف کنید.",
  "Preparing file…": "در حال آماده‌سازی فایل…",
  "The saved PDF is missing. Upload it again to process it.": "PDF ذخیره‌شده پیدا نشد؛ برای پردازش، دوباره آن را بارگذاری کنید.",
  "Building…": "در حال ساخت…",
  "Processing has started. Progress and the current stage are shown below.": "پردازش آغاز شد. پیشرفت و مرحله فعلی در پایین نمایش داده می‌شود.",
  "Processing failed ({status}).": "پردازش ناموفق بود ({status}).",
  "The server connection was lost while processing the PDF.": "اتصال به سرور هنگام پردازش PDF قطع شد.",
  "PDF processing was cancelled.": "پردازش PDF لغو شد.",
  "Could not save the CSV: {message}": "ذخیره CSV ممکن نشد: {message}",
  "Ready to download": "آماده دانلود",
  "Failed": "ناموفق",
  "Interrupted": "قطع‌شده",
  "Interrupted — process again": "قطع شد — دوباره پردازش کنید",
  "Processing was interrupted. Process the saved file again.": "پردازش قطع شد. فایل ذخیره‌شده را دوباره پردازش کنید.",
  "This file matches a previous upload. Resuming from its saved progress.": "این فایل با یک بارگذاری قبلی یکسان است؛ از پیشرفت ذخیره‌شده ادامه می‌دهیم.",
  "Linear course ready. Start teaching from the roadmap.": "دوره خطی آماده شد. تدریس را از نقشه راه شروع کنید.",
  "Graph saved to Neo4j and CSV is ready.": "گراف در Neo4j ذخیره شد و CSV آماده است.",
  "Linear course ready. Download the reading path CSV from the file list, then follow the roadmap.": "دوره خطی آماده است. CSV مسیر مطالعه را از فهرست فایل‌ها دانلود کنید و نقشه راه را دنبال کنید.",
  "Graph stored in Neo4j. Download the CSV from the file list.": "گراف در Neo4j ذخیره شد. CSV را از فهرست فایل‌ها دانلود کنید.",
  "reading path": "مسیر مطالعه",
  "knowledge graph": "گراف دانش",
  "graph": "گراف",
  "1 file": "یک فایل",
  "PDF selected. Build its {mode} when ready.": "PDF انتخاب شد. هر وقت آماده بودید {mode} آن را بسازید.",
  "Reading path CSV": "CSV مسیر مطالعه",
  "Graph stored in Neo4j + CSV": "گراف در Neo4j + CSV",
  "Source PDF": "PDF مبدا",
  "Result file unavailable": "فایل نتیجه در دسترس نیست",
  "Source file unavailable": "فایل مبدا در دسترس نیست",
  "Download original": "دانلود نسخه اصلی",
  "Download graph file": "دانلود فایل گراف",
  "Download reading path": "دانلود مسیر مطالعه",
  "No downloadable files for this course.": "فایل قابل دانلودی برای این دوره وجود ندارد.",
  "Learning progress": "پیشرفت یادگیری",
  "Download": "دانلود",
  "Download process log": "دانلود گزارش فرایند",
  "The saved original is missing from this browser.": "نسخه اصلی ذخیره‌شده در این مرورگر نیست.",
  "The saved CSV is missing. Process the source file again.": "CSV ذخیره‌شده نیست؛ فایل مبدا را دوباره پردازش کنید.",
  "Learner assessment · quiz report": "ارزیابی فراگیر · گزارش آزمون",
  "Final course assessment": "ارزیابی پایانی دوره",
  "Saved document · available to agent": "سند ذخیره‌شده · در دسترس ایجنت",
  "Imported graph · available to agent": "گراف درون‌ریزی‌شده · در دسترس ایجنت",

  // ── Application shell and views ─────────────────────────────────────────
  "Home": "خانه",
  "I-LMS home": "خانه I-LMS",
  "My Learning": "یادگیری من",
  "Delete course: {title}": "حذف دوره: {title}",
  "Delete course": "حذف دوره",
  "Actions for {title}": "گزینه‌های {title}",
  "Delete": "حذف",
  "Wait for this course’s current activity to finish before deleting it.": "پیش از حذف دوره، منتظر بمانید فعالیت فعلی آن پایان یابد.",
  "Are you sure you want to delete this course? Its chats, files, graph, and progress will be permanently deleted.": "آیا مطمئنید که می‌خواهید این دوره را حذف کنید؟ گفت‌وگوها، فایل‌ها، گراف و پیشرفت آن برای همیشه حذف خواهند شد.",
  "Could not delete course.": "حذف دوره ممکن نشد.",
  "Could not delete course: {message}": "حذف دوره ممکن نشد: {message}",
  "Pause": "توقف موقت",
  "Resume": "ادامه",
  "Set up": "تنظیم",
  "File actions": "گزینه‌های فایل",
  "Explore": "کاوش",
  "Library": "کتابخانه",
  "Knowledge Graphs": "گراف‌های دانش",
  "Recent activity": "فعالیت اخیر",
  "Search conversations": "جست‌وجوی گفت‌وگوها",
  "No conversations match your search.": "هیچ گفت‌وگویی با جست‌وجوی شما مطابقت ندارد.",
  "Clear conversation": "پاک کردن گفت‌وگو",
  "Clear this conversation’s messages? Course progress will be kept.": "پیام‌های این گفت‌وگو پاک شوند؟ پیشرفت دوره حفظ می‌شود.",
  "Delete PDF": "حذف فایل PDF",
  "Delete this original PDF? The course and generated resources will be kept.": "فایل PDF اصلی حذف شود؟ دوره و منابع تولیدشده حفظ می‌شوند.",
  "Could not delete the PDF.": "حذف فایل PDF امکان‌پذیر نبود.",
  "Settings": "تنظیمات",
  "Appearance": "ظاهر",
  "Light": "روشن",
  "Dark": "تیره",
  "Language": "زبان",
  "English": "انگلیسی",
  "Persian": "فارسی",
  "Close": "بستن",
  "Learner": "فراگیر",
  "Local workspace": "فضای کار محلی",
  "Local learner profile": "نمایه فراگیر محلی",
  "Primary": "اصلی",
  "Primary navigation": "ناوبری اصلی",
  "Open navigation": "باز کردن ناوبری",
  "Collapse sidebar": "جمع کردن نوار کناری",
  "Expand sidebar": "باز کردن نوار کناری",
  "Toggle context panel": "نمایش یا پنهان کردن پنل زمینه",
  "Close context panel": "بستن پنل زمینه",
  "Context": "زمینه",
  "Context panel": "پنل زمینه",
  "Course outline": "ساختار دوره",
  "Source documents": "اسناد مبدا",
  "Document context": "زمینه سند",
  "Graph context": "زمینه گراف",
  "Selected document": "سند انتخاب‌شده",
  "No document selected": "سندی انتخاب نشده است",
  "No source documents are available for this course.": "هیچ سند مبدایی برای این دوره در دسترس نیست.",
  "Start a conversation to see its context.": "برای دیدن زمینه، یک گفت‌وگو شروع کنید.",
  "Course workspace": "فضای کار دوره",
  "Course setup notifications": "اعلان‌های راه‌اندازی دوره",
  "Course progress": "پیشرفت دوره",
  "Course created": "دوره ساخته شد",
  "Course context": "زمینه دوره",
  "Your learning workspace": "فضای یادگیری شما",
  "Welcome back": "خوش آمدید",
  "Continue your courses, review your resources, and ask the assistant whenever you need help.": "دوره‌هایتان را ادامه دهید، منابع را مرور کنید و هر وقت کمک خواستید از دستیار بپرسید.",
  "Quick actions": "دسترسی‌های سریع",
  "Create course": "ساخت دوره",
  "Ask assistant": "پرسش از دستیار",
  "Open library": "باز کردن کتابخانه",
  "Explore graph": "کاوش گراف",
  "Continue learning": "ادامه یادگیری",
  "Pick up where you left off": "از همان‌جا که رها کردید ادامه دهید",
  "Recent courses": "دوره‌های اخیر",
  "Recent files": "فایل‌های اخیر",
  "Your courses": "دوره‌های شما",
  "View all": "مشاهده همه",
  "Learning progress": "پیشرفت یادگیری",
  "Recent course progress": "پیشرفت دوره‌های اخیر",
  "Conversations": "گفت‌وگوها",
  "Conversation": "گفت‌وگو",
  "Could not load conversation: {message}": "بارگذاری گفت‌وگو ممکن نشد: {message}",
  "Could not clear conversation: {message}": "پاک کردن گفت‌وگو ممکن نشد: {message}",
  "Next unit: {title}": "بخش بعدی: {title}",
  "Learning objective: {objective}": "هدف یادگیری: {objective}",
  "Choose how you would like to learn this unit.": "روش یادگیری این بخش را انتخاب کنید.",
  "Interactive lesson": "درس تعاملی",
  "Preparing your teaching plan…": "در حال آماده‌سازی طرح آموزشی شما…",
  "Resources": "منابع",
  "No courses yet": "هنوز دوره‌ای نیست",
  "Create your first course": "نخستین دوره خود را بسازید",
  "Upload a PDF or import an existing graph to start learning.": "برای شروع یادگیری، یک PDF بارگذاری کنید یا گراف موجودی را درون‌ریزی کنید.",
  "Your courses will appear here after you build one from a PDF.": "پس از ساخت دوره از روی PDF، دوره‌های شما اینجا نمایش داده می‌شوند.",
  "Open to load progress.": "برای بارگذاری پیشرفت، باز کنید.",
  "Progress appears when a course outline loads.": "پیشرفت وقتی ساختار دوره بارگذاری شود نمایش داده می‌شود.",
  "No recent activity": "فعالیت اخیری نیست",
  "Start a conversation": "شروع گفت‌وگو",
  "Start a conversation with the assistant about your documents.": "گفت‌وگویی با دستیار درباره اسناد خود شروع کنید.",
  "No messages yet": "هنوز پیامی نیست",
  "Open course": "باز کردن دوره",
  "Open course workspace": "باز کردن فضای کار دوره",
  "No course selected": "دوره‌ای انتخاب نشده است",
  "Choose a course or create one to begin.": "برای شروع یک دوره انتخاب کنید یا دوره‌ای بسازید.",
  "Browse library": "مرور کتابخانه",
  "Ask the assistant": "از دستیار بپرسید",
  "Outline": "ساختار",
  "AI Assistant": "دستیار هوشمند",
  "Ask about your documents": "درباره اسناد خود بپرسید",
  "New conversation": "گفت‌وگوی جدید",
  "Document for knowledge graph": "سند برای گراف دانش",
  "Build a course from a PDF": "ساخت دوره از روی PDF",
  "Choose material, configure the output, and start processing.": "مطالب را انتخاب کنید، خروجی را تنظیم کنید و پردازش را شروع کنید.",
  "Documents and resources": "اسناد و منابع",
  "Uploaded PDFs, processed courses, reading paths, imported graphs, and generated reports.": "PDF‌های بارگذاری‌شده، دوره‌های پردازش‌شده، مسیرهای مطالعه، گراف‌های درون‌ریزی‌شده و گزارش‌های تولیدشده.",
  "Search library": "جست‌وجوی کتابخانه",
  "Filter library": "فیلتر کتابخانه",
  "All": "همه",
  "Uploaded PDFs": "PDF‌های بارگذاری‌شده",
  "Processed courses": "دوره‌های پردازش‌شده",
  "Generated resources": "منابع تولیدشده",
  "No resources match your search.": "هیچ منبعی با جست‌وجوی شما مطابقت ندارد.",
  "Your library is empty": "کتابخانه شما خالی است",
  "Create a course to add documents and generated resources.": "برای افزودن اسناد و منابع تولیدشده، یک دوره بسازید.",
  "Explore topics and prerequisites": "کاوش موضوعات و پیش‌نیازها",
  "Inspect the topics, learning objectives, and prerequisite links for a processed document.": "موضوعات، اهداف یادگیری و پیوندهای پیش‌نیازی یک سند پردازش‌شده را بررسی کنید.",
  "View in library": "مشاهده در کتابخانه",
  "Your course is ready. Open the workspace to start learning, or find its files in the library.": "دوره شما آماده است. برای شروع یادگیری فضای کار را باز کنید یا فایل‌هایش را در کتابخانه ببینید.",
  "Theme, language, chats, and course progress are saved in this browser.": "تم، زبان، گفت‌وگوها و پیشرفت دوره در همین مرورگر ذخیره می‌شوند.",
  "{count} atoms": "{count} اتم",
  "{count} topics": "{count} موضوع",
  "{count} messages": "{count} پیام",
  "{done}/{total} atoms": "{done} از {total} اتم",
  "{done}/{total} chapters complete": "{done} از {total} فصل کامل شد",

  // ── Errors ───────────────────────────────────────────────────────────────
  "Something needs your attention": "چیزی نیاز به توجه شما دارد",
  "Dismiss notification": "بستن اعلان",
  "No document selected yet. Upload a PDF or choose a processed document to start your course.": "هنوز سندی انتخاب نشده است. برای شروع دوره، یک PDF بارگذاری کنید یا یک سند پردازش‌شده انتخاب کنید.",
  "No chats yet. Upload a PDF to begin.": "هنوز گفت‌وگویی نیست. برای شروع، یک PDF بارگذاری کنید.",
  "An unexpected error occurred.": "خطای غیرمنتظره‌ای رخ داد.",

  // ── View subtitles and labels ────────────────────────────────────────────
  "Focused course workspace": "فضای کار دوره",
  "Ask questions about your documents": "پرسش درباره اسناد شما",
  "Turn a PDF into a structured course": "تبدیل PDF به دوره‌ای ساختارمند",
  "Documents, reading paths, and generated resources": "اسناد، مسیرهای مطالعه و منابع تولیدشده",
  "Complete": "کامل",
  "Lesson progress": "پیشرفت درس",
  "[Math renderer unavailable]": "[نمایشگر ریاضی در دسترس نیست]",
  "[Invalid math expression]": "[عبارت ریاضی نامعتبر]",
  "Invalid math expression": "عبارت ریاضی نامعتبر",

  // ── Server / backend messages ────────────────────────────────────────────
  "check_database.py is missing from this deployment.": "فایل check_database.py در این استقرار وجود ندارد.",
  "Database checks timed out after 12 seconds.": "بررسی پایگاه داده پس از ۱۲ ثانیه بی‌پاسخ ماند.",
  "Choose textbook or lecture notes.": "کتاب درسی یا جزوه را انتخاب کنید.",
  "Choose knowledge graph or linear reading path.": "گراف دانش یا مسیر مطالعه خطی را انتخاب کنید.",
  "Enter a course name up to 80 characters.": "نام دوره را تا ۸۰ نویسه وارد کنید.",
  "Upload a PDF file.": "یک فایل PDF بارگذاری کنید.",
  "The PDF must be smaller than 20 MB.": "حجم PDF باید کمتر از ۲۰ مگابایت باشد.",
  "Could not receive the uploaded PDF.": "دریافت PDF بارگذاری‌شده ممکن نشد.",
  "The uploaded PDF is empty.": "PDF بارگذاری‌شده خالی است.",
  "The graph processor file is missing from this deployment.": "فایل پردازشگر گراف در این استقرار وجود ندارد.",
  "The Bachelor project source folder is missing. Set BACHELOR_PROJECT_DIR to the project folder.": "پوشه منبع پروژه پیدا نشد. متغیر BACHELOR_PROJECT_DIR را روی پوشه پروژه تنظیم کنید.",
  "Graph generation timed out after 45 minutes. Try a smaller PDF.": "تولید گراف پس از ۴۵ دقیقه بی‌پاسخ ماند. PDF کوچک‌تری را امتحان کنید.",
  "The graph processor stopped unexpectedly. Check the server logs for details.": "پردازشگر گراف به‌طور غیرمنتظره متوقف شد. جزئیات را در گزارش‌های سرور ببینید.",
  "The graph processor returned an empty CSV.": "پردازشگر گراف یک CSV خالی برگرداند.",
  "Invalid file request.": "درخواست فایل نامعتبر است.",
  "Use GET to download a saved file.": "برای دانلود فایل ذخیره‌شده از GET استفاده کنید.",
  "Use POST to import a graph.": "برای درون‌ریزی گراف از POST استفاده کنید.",
  "Choose a non-empty graph file.": "یک فایل گراف غیرخالی انتخاب کنید.",
  "The graph could not be imported.": "درون‌ریزی گراف ممکن نشد.",
  "Use GET to download the graph.": "برای دانلود گراف از GET استفاده کنید.",
  "Invalid graph id.": "شناسه گراف نامعتبر است.",
  "Imported graph export was not found.": "خروجی گراف درون‌ریزی‌شده پیدا نشد.",
  "Use GET to download the graph log.": "برای دانلود گزارش گراف از GET استفاده کنید.",
  "Invalid graph log id.": "شناسه گزارش گراف نامعتبر است.",
  "Invalid graph log path.": "مسیر گزارش گراف نامعتبر است.",
  "Graph generation log was not found.": "گزارش تولید گراف پیدا نشد.",
  "Use POST for agent requests.": "برای درخواست‌های ایجنت از POST استفاده کنید.",
  "Teaching language must be fa or en.": "زبان تدریس باید fa یا en باشد.",
  "Select an uploaded document first.": "ابتدا یک سند بارگذاری‌شده انتخاب کنید.",
  "A valid chat id is required for the learning record.": "برای ثبت یادگیری، شناسه گفت‌وگوی معتبر لازم است.",
  "Choose a valid quiz action.": "یک کنش آزمون معتبر انتخاب کنید.",
  "Choose a valid roadmap action.": "یک کنش نقشه راه معتبر انتخاب کنید.",
  "Agent request failed.": "درخواست ایجنت ناموفق بود.",
  "Use GET to download the quiz report.": "برای دانلود گزارش آزمون از GET استفاده کنید.",
  "Invalid quiz report request.": "درخواست گزارش آزمون نامعتبر است.",
  "Quiz report is not ready.": "گزارش آزمون هنوز آماده نیست.",
  "Use POST to process a PDF.": "برای پردازش PDF از POST استفاده کنید.",
  "Use GET to check the database.": "برای بررسی پایگاه داده از GET استفاده کنید.",
  "Use GET to check processing progress.": "برای بررسی پیشرفت پردازش از GET استفاده کنید.",
  "Processing job was not found.": "کار پردازش پیدا نشد.",
  "Could not start graph processing. Check the server logs and project configuration.": "شروع پردازش گراف ممکن نشد. گزارش‌های سرور و پیکربندی پروژه را بررسی کنید.",
  "Sending PDF to the server.": "ارسال PDF به سرور.",
  "Validating upload": "اعتبارسنجی بارگذاری",
  "Receiving PDF": "دریافت PDF",
  "Starting processor": "راه‌اندازی پردازشگر",
  "Writing CSV": "نوشتن CSV"
};

function interpolateUITemplate(value, vars) {
  if (!vars) return value;
  let result = value;
  for (const name of Object.keys(vars)) {
    result = result.split('{' + name + '}').join(String(vars[name]));
  }
  return result;
}

const MISSING_UI_KEYS = new Set();
window.__missingUIKeys = MISSING_UI_KEYS;
window.auditMissingUITranslations = function auditMissingUITranslations() {
  return Array.from(MISSING_UI_KEYS).sort();
};

// Backend messages that interpolate runtime values (paths, byte counts,
// checkpoint stages) cannot be exact dictionary keys. Translate them with
// anchored patterns so Persian mode never falls back to English for them.
const PERSIAN_DYNAMIC_PATTERNS = [
  {
    pattern: /^Python was not found \((.+)\)\. Install Python 3\.12 and project dependencies, or set PYTHON to the Python executable path\.$/,
    replace: (_, python) => `پایتون پیدا نشد (${python}). Python 3.12 و وابستگی‌های پروژه را نصب کنید یا متغیر PYTHON را روی مسیر اجرایی پایتون تنظیم کنید.`,
  },
  {
    pattern: /^Python was not found \((.+)\)\. Set PYTHON to the Python executable path\.$/,
    replace: (_, python) => `پایتون پیدا نشد (${python}). متغیر PYTHON را روی مسیر اجرایی پایتون تنظیم کنید.`,
  },
  {
    pattern: /^Uploading PDF \((\d+) of (\d+) bytes\)\.$/,
    replace: (_, size, expected) => `بارگذاری PDF (${size} از ${expected} بایت).`,
  },
  {
    pattern: /^This file matches the previous upload\. Resuming from (.+)\.$/,
    replace: (_, stage) => `این فایل با بارگذاری قبلی مطابقت دارد. ادامه از ${stage}.`,
  },
];

function translateDynamicPersian(key) {
  for (const entry of PERSIAN_DYNAMIC_PATTERNS) {
    const match = entry.pattern.exec(key);
    if (match) return entry.replace(...match);
  }
  return null;
}

window.t = function translateUI(key, vars) {
  if (typeof key !== 'string') return String(key ?? '');
  let value = key;
  if (window.uiLanguage === 'fa') {
    if (Object.prototype.hasOwnProperty.call(PERSIAN_UI_STRINGS, key)) {
      value = PERSIAN_UI_STRINGS[key];
    } else {
      const dynamic = translateDynamicPersian(key);
      if (dynamic !== null) {
        value = dynamic;
      } else if (key && !/[\u0600-\u06FF]/.test(key) && !MISSING_UI_KEYS.has(key)) {
        // Record untranslated UI keys instead of silently hiding them. Content
        // (atom titles, English source passages) legitimately falls back and is
        // still surfaced here for development-time auditing.
        MISSING_UI_KEYS.add(key);
        if (typeof console !== 'undefined' && typeof console.warn === 'function') {
          console.warn('[i18n] Missing Persian translation for key:', key);
        }
      }
    }
  }
  return interpolateUITemplate(value, vars);
};

window.normalizeSearchText = function normalizeSearchText(value) {
  return String(value ?? '').normalize('NFKC').toLowerCase()
    .replace(/\u064a|\u0649/g, '\u06cc')
    .replace(/\u0643/g, '\u06a9')
    .replace(/[\u064b-\u065f\u0670\u0640\u200c\u200d]/g, '')
    .replace(/[\u0660-\u0669\u06f0-\u06f9]/g, digit => String(digit.charCodeAt(0) & 15))
    .trim();
};

function storedUILanguage() {
  try {
    const stored = localStorage.getItem(UI_LANGUAGE_STORAGE_KEY);
    if (stored === 'fa' || stored === 'en') return stored;
  } catch (error) { /* storage can be unavailable in private contexts */ }
  return null;
}

function browserUILanguage() {
  const languages = typeof navigator !== 'undefined' && Array.isArray(navigator.languages) && navigator.languages.length
    ? navigator.languages : (typeof navigator !== 'undefined' && navigator.language ? [navigator.language] : []);
  for (const language of languages) {
    if (/^fa\b|^fa-/i.test(language)) return 'fa';
    if (/^en\b|^en-/i.test(language)) return 'en';
  }
  return 'en';
}

function applyStaticUITranslations(root) {
  const scope = root && root.querySelectorAll ? root : document;
  for (const node of scope.querySelectorAll('[data-i18n]')) {
    node.textContent = window.t(node.getAttribute('data-i18n'));
  }
  for (const node of scope.querySelectorAll('[data-i18n-placeholder]')) {
    node.setAttribute('placeholder', window.t(node.getAttribute('data-i18n-placeholder')));
  }
  for (const node of scope.querySelectorAll('[data-i18n-aria-label]')) {
    node.setAttribute('aria-label', window.t(node.getAttribute('data-i18n-aria-label')));
  }
  for (const node of scope.querySelectorAll('[data-i18n-title]')) {
    node.setAttribute('title', window.t(node.getAttribute('data-i18n-title')));
  }
}

function applyUILanguageChrome() {
  const isPersian = window.uiLanguage === 'fa';
  document.documentElement.lang = isPersian ? 'fa' : 'en';
  document.documentElement.dir = isPersian ? 'rtl' : 'ltr';
  document.title = window.t('I-LMS · AI Learning Platform');
  const languageToggle = document.getElementById('language-toggle');
  if (languageToggle) {
    const label = languageToggle.querySelector('.language-toggle-label');
    if (label) label.textContent = isPersian ? 'فا' : 'EN';
    languageToggle.setAttribute('aria-label', window.t('Switch interface language'));
    languageToggle.setAttribute('title', window.t('Switch interface language'));
  }
  const themeToggle = document.getElementById('theme-toggle');
  if (themeToggle) {
    themeToggle.setAttribute('aria-label', window.t('Toggle theme'));
    themeToggle.setAttribute('title', window.t('Toggle theme'));
  }
  applyStaticUITranslations(document);
}

window.displayLearningObjective = function displayLearningObjective(objective, language = window.uiLanguage) {
  const text = String(objective || '');
  if (language !== 'fa' || !/[\u0600-\u06ff]/.test(text)) return text;
  return text.replace(/^\s*the\s+learner\s+can\s+/i, 'یادگیرنده می‌تواند ');
};

window.setUILanguage = function setUILanguage(language) {
  const next = language === 'fa' ? 'fa' : 'en';
  const changed = next !== window.uiLanguage;
  window.uiLanguage = next;
  try { localStorage.setItem(UI_LANGUAGE_STORAGE_KEY, next); } catch (error) { /* ignore */ }
  if (changed) {
    applyUILanguageChrome();
    document.dispatchEvent(new CustomEvent('uilanguagechange', { detail: { language: next } }));
  }
  return next;
};

window.setUITheme = function setUITheme(theme) {
  const next = theme === 'dark' ? 'dark' : 'light';
  window.uiTheme = next;
  try { localStorage.setItem(UI_THEME_STORAGE_KEY, next); } catch (error) { /* ignore */ }
  document.documentElement.dataset.theme = next;
  const metaTheme = document.querySelector('meta[name="theme-color"]');
  if (metaTheme) metaTheme.setAttribute('content', next === 'dark' ? '#0c1018' : '#f7f8fb');
  return next;
};

window.setUIPalette = function setUIPalette(palette) {
  const next = UI_PALETTES.includes(palette) ? palette : 'forest';
  window.uiPalette = next;
  document.documentElement.dataset.palette = next;
  try { localStorage.setItem(UI_PALETTE_STORAGE_KEY, next); } catch (error) { /* ignore */ }
  return next;
};

(function initializeUIChrome() {
  const language = storedUILanguage() || browserUILanguage();
  let theme = null;
  try {
    const stored = localStorage.getItem(UI_THEME_STORAGE_KEY);
    if (stored === 'dark' || stored === 'light') theme = stored;
  } catch (error) { /* ignore */ }
  if (!theme) {
    const darkQuery = typeof window.matchMedia === 'function' ? window.matchMedia('(prefers-color-scheme: dark)') : null;
    theme = darkQuery && darkQuery.matches ? 'dark' : 'light';
  }
  window.setUITheme(theme);
  let palette = null;
  try { palette = localStorage.getItem(UI_PALETTE_STORAGE_KEY); } catch (error) { /* ignore */ }
  window.setUIPalette(palette);
  window.setUILanguage(language);

  const languageToggle = document.getElementById('language-toggle');
  if (languageToggle) languageToggle.addEventListener('click', () => {
    window.setUILanguage(window.uiLanguage === 'fa' ? 'en' : 'fa');
  });
  const themeToggle = document.getElementById('theme-toggle');
  if (themeToggle) themeToggle.addEventListener('click', () => {
    window.setUITheme(window.uiTheme === 'dark' ? 'light' : 'dark');
  });
})();
