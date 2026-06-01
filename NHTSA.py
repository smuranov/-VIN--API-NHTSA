"""Модуль для расшифровки VIN-кода через API NHTSA (все 5 методов)."""

import logging
from typing import List

import requests
import telebot
from telebot import types

from bot_func_abc import AtomicBotFunctionABC


class VinDecoderBotFunction(AtomicBotFunctionABC):
    """Расшифровка VIN через API NHTSA с выбором метода."""

    commands: List[str] = ["vin", "decode"]
    authors: List[str] = ["Smuranov"]
    about: str = "Расшифровка VIN автомобиля"
    description: str = "Выбери метод расшифровки и введи VIN код."
    state: bool = True

    def __init__(self):
        super().__init__()
        self.bot: telebot.TeleBot | None = None
        self.user_method = {}  

    def set_handlers(self, bot: telebot.TeleBot) -> None:
        self.bot = bot

        @bot.message_handler(commands=self.commands)
        def show_methods(message: types.Message) -> None:
            """Показываем кнопки с методами расшифровки."""
            markup = types.InlineKeyboardMarkup(row_width=1)
            methods = [
                ("1️⃣ Стандартная", 1),
                ("2️⃣ Плоский формат (удобный)", 2),
                ("3️⃣ Расширенная", 3),
                ("4️⃣ Расширенная плоская", 4),
                ("5️⃣ Расшифровка WMI", 5)
            ]
            
            for name, method_id in methods:
                markup.add(types.InlineKeyboardButton(
                    name, callback_data=f"vin_method_{method_id}"
                ))
            
            bot.send_message(
                message.chat.id,
                "Выбери метод расшифровки VIN:",
                reply_markup=markup
            )

        @bot.callback_query_handler(func=lambda call: call.data.startswith("vin_method_"))
        def save_method(call: types.CallbackQuery) -> None:
            """Сохраняем выбранный метод и просим VIN."""
            method_id = int(call.data.split("_")[2])
            user_id = call.from_user.id
            self.user_method[user_id] = method_id
            
            bot.delete_message(call.message.chat.id, call.message.message_id)
            
            sent_msg = bot.send_message(
                call.message.chat.id,
                f"✅ Выбран метод #{method_id}\n\n Введи VIN код (17 символов):"
            )
            bot.register_next_step_handler(sent_msg, self.process_vin)

    def process_vin(self, message: types.Message) -> None:
        """Расшифровываем VIN выбранным методом."""
        chat_id = message.chat.id
        user_id = message.from_user.id
        vin = message.text.strip().upper()
        
        if len(vin) != 17 or not vin.isalnum():
            self.bot.send_message(chat_id, " Неверный VIN! 17 символов (A-Z, 0-9)")
            return
        
        method_id = self.user_method.get(user_id, 2)  
        
        endpoints = {
            1: f"/DecodeVin/{vin}",
            2: f"/DecodeVinValues/{vin}",
            3: f"/DecodeVinExtended/{vin}",
            4: f"/DecodeVinValuesExtended/{vin}",
        }
        
        if method_id == 5:
            url = f"https://vpic.nhtsa.dot.gov/api/vehicles/DecodeWMI/{vin[:3]}?format=json"
        else:
            url = f"https://vpic.nhtsa.dot.gov/api/vehicles{endpoints[method_id]}?format=json"
        
        processing_msg = self.bot.send_message(chat_id, f"🔍 Расшифровываю {vin}...")
        
        try:
            response = requests.get(url, timeout=10)
            data = response.json()
            results = data.get("Results", [])
            
            if not results:
                self.bot.send_message(chat_id, "❌ VIN не найден")
                return
            
            if method_id == 2 or method_id == 4:
                text = self._format_flat(results[0], vin)
            elif method_id == 5:
                text = self._format_wmi(results[0], vin[:3])
            else:
                text = self._format_hierarchical(results, vin)
            
            self.bot.delete_message(chat_id, processing_msg.message_id)
            self.bot.send_message(chat_id, text, parse_mode="HTML")
            
        except Exception as e:
            logging.error(e)
            self.bot.send_message(chat_id, "❌ Ошибка API")

    def _format_flat(self, car: dict, vin: str) -> str:
        """Форматируем плоский ответ (методы 2 и 4)."""
        fields = [
            ("Make", "Марка"), ("Model", "Модель"), ("ModelYear", "Год"),
            ("BodyClass", "Кузов"), ("FuelTypePrimary", "Топливо"),
            ("EngineCylinders", "Цилиндры"), ("DriveType", "Привод"),
            ("PlantCountry", "Страна")
        ]
        lines = [f"🚗 VIN: {vin}", "─" * 25]
        for eng, rus in fields:
            val = car.get(eng)
            if val and val != "Not Applicable":
                lines.append(f"• {rus}: {val}")
        return "\n".join(lines)

    def _format_hierarchical(self, results: list, vin: str) -> str:
        """Форматируем иерархический ответ (методы 1 и 3)."""
        lines = [f"🚗 VIN: {vin}", "─" * 25]
        for item in results[:15]:
            var = item.get("Variable")
            val = item.get("Value")
            if var and val and val != "Not Applicable":
                lines.append(f"• {var}: {val}")
        return "\n".join(lines)

    def _format_wmi(self, data: dict, wmi: str) -> str:
        """Форматируем ответ для WMI (метод 5)."""
        lines = [
            f"🏭 WMI: {wmi}",
            "─" * 25,
            f"• Производитель: {data.get('Make', '?')}",
            f"• Компания: {data.get('ManufacturerName', '?')}",
            f"• Страна: {data.get('Country', '?')}"
        ]
        return "\n".join(lines)