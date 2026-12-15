from medical_survey import SurveyEngine, BotMessage


def _get_id(patient):
    if patient is None:
        return None
    if hasattr(patient, "keys") and "id" in patient.keys():
        return int(patient["id"])
    if hasattr(patient, "id"):
        return int(patient.id)
    if isinstance(patient, int):
        return patient
    raise TypeError("get_patient_by_vk должен вернуть строку БД/dict/объект с id или число")


def send_vk_messages(vk, user_id: int, messages: list[BotMessage]) -> None:
    from vk_api.keyboard import VkKeyboard
    from vk_api.utils import get_random_id

    for item in messages:
        params = {"user_id": int(user_id), "random_id": get_random_id(), "message": item.text}
        if item.buttons:
            keyboard = VkKeyboard(one_time=True)
            for i, label in enumerate(item.buttons):
                if i and i % 3 == 0:
                    keyboard.add_line()
                keyboard.add_button(label)
            params["keyboard"] = keyboard.get_keyboard()
        else:
            params["keyboard"] = VkKeyboard.get_empty_keyboard()
        message_id = vk.messages.send(**params)
        # В журнал записываются только технические данные; медицинские ответы не выводятся.
        print(f"[VK] Отправлено сообщение {message_id}; кнопок: {len(item.buttons)}", flush=True)


def handle_survey_message(
    engine: SurveyEngine,
    user_id: int,
    text: str,
    get_patient_by_vk,
    vk,
) -> bool:
    """True — сообщение обработано опросником; False — команда обрабатывается ботом."""
    print("[VK] Сообщение передано обработчику опроса", flush=True)
    command = text.strip().casefold()
    starts_survey = command in {"начать опрос", "пройти опрос"}
    patient_id = _get_id(get_patient_by_vk(user_id))
    if starts_survey:
        if patient_id is None:
            send_vk_messages(vk, user_id, [BotMessage("Сначала зарегистрируйтесь у медицинского работника.")])
            return True
        responses = engine.start(patient_id)
    elif patient_id is not None and engine.has_active(patient_id):
        responses = engine.reply(patient_id, text)
    else:
        return False
    print(f"[ОПРОС] Подготовлено сообщений: {len(responses)}", flush=True)
    send_vk_messages(vk, user_id, responses)
    return True
