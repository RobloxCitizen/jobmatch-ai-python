import streamlit as st
import requests
import json
import re
from pypdf import PdfReader

# hh.ru / rabota.by API не требует ключа для поиска вакансий,
# но хочет видеть User-Agent у анонимных запросов.
HH_HEADERS = {"User-Agent": "JobMatchAI-Portfolio/1.0 (student project)"}


# --- 1. Извлечение текста резюме ---
def extract_text_from_file(uploaded_file):
    if uploaded_file.name.endswith('.pdf'):
        pdf_reader = PdfReader(uploaded_file)
        return "".join(page.extract_text() or "" for page in pdf_reader.pages)
    return uploaded_file.read().decode("utf-8")


# --- 2. Локальный запасной список вакансий (если API недоступен) ---
def fetch_local_vacancies():
    return [
        {
            "title": "Ведущий менеджер по продажам",
            "description": "B2B продажи, работа с ключевыми клиентами, увеличение прибыли, долгосрочные партнерские отношения.",
            "url": "",
        },
        {
            "title": "Java/Python Developer",
            "description": "Работа с REST API, интеграция нейросетей, написание чистого кода.",
            "url": "",
        },
        {
            "title": "AI Engineer",
            "description": "Оркестрация агентов, RAG, деплой моделей на Hugging Face Spaces.",
            "url": "",
        },
    ]


# --- 3. Реальные вакансии с hh.ru / rabota.by ---
def fetch_real_vacancies(query, host="hh.ru", area="1002", per_page=10):
    """
    hh.ru и rabota.by работают на одном API (api.hh.ru).
    Конкретная площадка выбирается параметром host,
    area=1002 — это код города Минск.
    """
    params = {
        "text": query,
        "area": area,
        "host": host,
        "per_page": per_page,
        "order_by": "publication_time",
    }
    try:
        response = requests.get(
            "https://api.hh.ru/vacancies",
            params=params,
            headers=HH_HEADERS,
            timeout=10,
        )
        response.raise_for_status()
        items = response.json().get("items", [])
    except Exception as e:
        st.warning(f"Не удалось получить вакансии с {host}: {e}. Используем локальный список.")
        return fetch_local_vacancies()

    vacancies = []
    for item in items:
        snippet = item.get("snippet") or {}
        raw_description = " ".join(
            filter(None, [snippet.get("requirement"), snippet.get("responsibility")])
        )
        # hh.ru подсвечивает совпадения тегами <highlighttext> — убираем любые html-теги
        description = re.sub(r"<[^<]+?>", "", raw_description) or "Описание не указано"
        vacancies.append(
            {
                "title": item.get("name", "Без названия"),
                "description": description,
                "url": item.get("alternate_url", ""),
            }
        )

    return vacancies if vacancies else fetch_local_vacancies()


# --- 4. Подбор вакансий нейросетью ---
def get_ai_matches(resume_text, vacancies, api_key, api_url):
    if not api_key:
        return [
            {
                "vacancyTitle": vacancies[0]["title"],
                "reason": "Тестовое совпадение. Это заглушка, так как API-ключ не введен.",
            }
        ]

    prompt = f"Резюме:\n{resume_text}\n\nВакансии:\n"
    for i, v in enumerate(vacancies):
        prompt += f"{i + 1}. {v['title']}: {v['description']}\n"
    prompt += (
        "\nВыбери от 1 до 3 наиболее подходящих вакансий. Верни ответ СТРОГО "
        "в формате JSON-массива: [{\"vacancyTitle\": \"Название\", \"reason\": \"Причина\"}]"
    )

    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
    }
    data = {
        "model": "gpt-4o-mini",
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.5,
    }

    try:
        response = requests.post(api_url, headers=headers, json=data, timeout=30)
        response.raise_for_status()

        result_content = response.json()["choices"][0]["message"]["content"]
        # снимаем обёртку ```json ... ``` если модель её добавила
        result_content = re.sub(r"^```(?:json)?\s*|\s*```$", "", result_content.strip())

        return json.loads(result_content)
    except Exception as e:
        return [{"vacancyTitle": "Ошибка API", "reason": f"Детали ошибки: {str(e)}"}]


# --- Настройка интерфейса ---
st.set_page_config(page_title="JobMatch AI", page_icon="💼", layout="centered")

with st.sidebar:
    st.header("Настройки")
    st.write("🔑 Подключение AIHubMix")
    api_key_input = st.text_input("Введите API-ключ:", type="password")
    api_url_input = st.text_input(
        "URL API-сервера:",
        value="https://aihubmix.com/v1/chat/completions",
    )
    st.markdown("*При публикации проекта ключ будет спрятан на сервере, чтобы никто не мог его украсть.*")

st.title("💼 JobMatch AI")
st.write("Превратите поиск работы в удовольствие: ИИ подберет идеальные вакансии по вашему резюме.")
st.markdown("---")

uploaded_file = st.file_uploader("Загрузите резюме (.pdf или .txt, до 2 МБ)", type=["pdf", "txt"])
source = st.selectbox("Выберите источник вакансий:", ["Локальные данные", "hh.ru", "rabota.by"])

search_query = "developer"
if source != "Локальные данные":
    search_query = st.text_input(
        "По какой должности искать вакансии?",
        value="Python разработчик",
    )

st.markdown("---")

if st.button("Найти совпадения", type="primary"):
    if uploaded_file is not None:
        with st.spinner("Анализируем резюме и ищем вакансии..."):
            resume_text = extract_text_from_file(uploaded_file)

            if resume_text.strip():
                if source == "hh.ru":
                    vacancies = fetch_real_vacancies(search_query, host="hh.ru")
                elif source == "rabota.by":
                    vacancies = fetch_real_vacancies(search_query, host="rabota.by")
                else:
                    vacancies = fetch_local_vacancies()

                vacancies_by_title = {v["title"]: v for v in vacancies}

                matches = get_ai_matches(resume_text, vacancies, api_key_input, api_url_input)

                st.subheader("🎉 Результаты анализа:")
                for match in matches:
                    title = match.get("vacancyTitle", "Неизвестно")
                    original = vacancies_by_title.get(title, {})
                    with st.container():
                        st.success(f"Вакансия: {title}")
                        st.info(f"Почему подходит: {match.get('reason', 'Нет описания')}")
                        if original.get("url"):
                            st.markdown(f"[Открыть вакансию →]({original['url']})")
            else:
                st.error("Не удалось извлечь текст из файла.")
    else:
        st.warning("Пожалуйста, сначала загрузите файл резюме.")
