import sqlite3
from datetime import datetime, timedelta, timezone
from aiogram import Bot, Dispatcher, F, types
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.fsm.state import State, StatesGroup
from aiogram.filters import Command
import asyncio
from dotenv import load_dotenv
import os

# Load environment variables (BOT_TOKEN, OWNER_ID)
load_dotenv()
BOT_TOKEN = os.getenv("BOT_TOKEN")
# Ensure OWNER_ID is an integer
try:
    OWNER_ID = int(os.getenv("OWNER_ID"))
except (TypeError, ValueError):
    # Handle case where OWNER_ID is missing or not a valid integer
    print("Error: OWNER_ID is missing or invalid in .env file.")
    exit()

bot = Bot(token=BOT_TOKEN)
storage = MemoryStorage()
dp = Dispatcher(storage=storage)

# Database Setup
# Renamed database file
conn = sqlite3.connect("honkai_bot.db")
cursor = conn.cursor()

# Create 'admins' table
cursor.execute("""
CREATE TABLE IF NOT EXISTS admins (
    user_id INTEGER PRIMARY KEY
)
""")

# Create the 'content' table with separate time columns
cursor.execute("""
CREATE TABLE IF NOT EXISTS content (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    section TEXT,
    title TEXT,
    name TEXT,
    end_time_asia TEXT,
    end_time_europe TEXT,
    end_time_america TEXT,
    description TEXT,
    image_file_id TEXT
)
""")

# Create 'server_offsets' table
cursor.execute("""
CREATE TABLE IF NOT EXISTS server_offsets (
    server TEXT PRIMARY KEY,
    offset_hours INTEGER
)
""")

conn.commit()

# Populate default admins and server offsets
cursor.execute("INSERT OR IGNORE INTO admins (user_id) VALUES (?)", (OWNER_ID,))
# Assuming the same server offsets for Honkai: Star Rail (Asia: UTC+8, Europe: UTC+1, America: UTC-5)
cursor.execute("INSERT OR IGNORE INTO server_offsets (server, offset_hours) VALUES (?, ?)", ('asia', 8)) # UTC+8
cursor.execute("INSERT OR IGNORE INTO server_offsets (server, offset_hours) VALUES (?, ?)", ('europe', 1)) # UTC+1
cursor.execute("INSERT OR IGNORE INTO server_offsets (server, offset_hours) VALUES (?, ?)", ('america', -5)) # UTC-5
conn.commit()

def is_admin(user_id: int) -> bool:
    """Checks if a user is an admin."""
    cursor.execute("SELECT 1 FROM admins WHERE user_id = ?", (user_id,))
    return cursor.fetchone() is not None

def time_left_str(end_time: datetime, now: datetime) -> str:
    """Calculates and formats the time remaining in Arabic."""
    diff = end_time - now
    total_seconds = int(diff.total_seconds())
    if total_seconds <= 0:
        return "انتهى."

    days = total_seconds // 86400
    hours = (total_seconds % 86400) // 3600
    minutes = (total_seconds % 3600) // 60
    seconds = total_seconds % 60

    return f"{days} يوم و {hours} ساعة و {minutes} دقيقة و {seconds} ثانية"

def parse_end_datetime(date_time_str: str, offset_hours: int = 0) -> datetime | None:
    """Parses a datetime string with an offset and converts it to UTC."""
    try:
        # Create a timezone with the specified offset
        tz = timezone(timedelta(hours=offset_hours))
        # Parse the string and attach the timezone
        end_time = datetime.strptime(date_time_str, "%Y-%m-%d %H:%M:%S").replace(tzinfo=tz)
        # Convert it to UTC for consistent comparison
        return end_time.astimezone(timezone.utc)
    except Exception:
        return None

class UpdateContent(StatesGroup):
    """FSM states for content update process."""
    waiting_for_title_and_name = State()
    waiting_for_title = State()
    waiting_for_event_text = State()
    waiting_for_asia_time = State()
    waiting_for_europe_time = State()
    waiting_for_america_time = State()
    waiting_for_photo = State()

# --- Admin Commands for Setting Content ---

# Unified handler for setting single-title content
@dp.message(Command(
    'setbanner',
    'setbanner_ar',
    'setmemory_of_chaos', # New command
    'setmemory_of_chaos_ar', # New command
    'setpure_fiction', # New command
    'setpure_fiction_ar', # New command
    'setapocalypse_shadow', # New command
    'setapocalypse_shadow_ar' # New command
))
async def cmd_start_update_single_title_only(message: types.Message, state: FSMContext, command: Command):
    if not is_admin(message.from_user.id):
        await message.reply("🚫 ليس لديك صلاحية تعديل المحتوى.")
        return

    command_text = command.command
    # Extract the section name (e.g., 'banner', 'memory_of_chaos')
    await state.update_data(section=command_text.replace("set", "").replace("_ar", ""))

    if 'banner' in command_text:
        await message.reply(
            "أرسل البيانات بهذا الشكل:\n"
            "عنوان المحتوى ; اسم البنر\n"
            "مثال:\n"
            "بنرات 2.8 النصف الاول ; أتشيرو + سوان\n"
        )
        await state.set_state(UpdateContent.waiting_for_title_and_name)
    else:
        # memory_of_chaos, pure_fiction, apocalypse_shadow
        await message.reply(
            "أرسل البيانات بهذا الشكل:\n"
            "عنوان المحتوى\n"
            "مثال:\n"
            "ذاكرة الفوضى 2.8\n"
        )
        await state.set_state(UpdateContent.waiting_for_title)

@dp.message(Command('setevents', 'setevents_ar'))
async def cmd_start_update_events(message: types.Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        await message.reply("🚫 ليس لديك صلاحية تعديل المحتوى.")
        return
    await state.update_data(section='events')
    await message.reply(
        "أرسل البيانات بهذا الشكل لإضافة حدث جديد:\n"
        "اسم الحدث ; YYYY-MM-DD HH:MM:SS\n"
        "مثال:\n"
        "حدث جديد ; 2025-10-25 15:30:00\n"
        "(هذا التوقيت يتم اعتباره توقيت سيرفر آسيا)"
    )
    await state.set_state(UpdateContent.waiting_for_event_text)

# --- FSM Handlers ---

@dp.message(UpdateContent.waiting_for_title, F.content_type == types.ContentType.TEXT)
async def process_title(message: types.Message, state: FSMContext):
    title = message.text.strip()
    if not title:
        await message.reply("❌ العنوان لا يمكن أن يكون فارغًا. يرجى إرسال: عنوان المحتوى")
        return

    await state.update_data(title=title, name="")
    await message.reply("يرجى إدخال وقت انتهاء سيرفر آسيا: YYYY-MM-DD HH:MM:SS")
    await state.set_state(UpdateContent.waiting_for_asia_time)

@dp.message(UpdateContent.waiting_for_title_and_name, F.content_type == types.ContentType.TEXT)
async def process_title_and_name(message: types.Message, state: FSMContext):
    text = message.text
    parts = [p.strip() for p in text.split(";", 1)]

    if len(parts) < 2:
        await message.reply("❌ الخطأ في الصيغة.\nالصيغة:\nعنوان المحتوى ; اسم البنر")
        return

    title = parts[0]
    name = parts[1]

    await state.update_data(title=title, name=name)
    await message.reply("يرجى إدخال وقت انتهاء سيرفر آسيا: YYYY-MM-DD HH:MM:SS")
    await state.set_state(UpdateContent.waiting_for_asia_time)

@dp.message(UpdateContent.waiting_for_event_text, F.content_type == types.ContentType.TEXT)
async def process_event_text(message: types.Message, state: FSMContext):
    text = message.text
    parts = [p.strip() for p in text.split(";", 1)]

    if len(parts) < 2:
        await message.reply("❌ الخطأ في الصيغة.\nالصيغة:\nاسم الحدث ; YYYY-MM-DD HH:MM:SS")
        return

    name = parts[0]
    # Use parse_end_datetime with Asia's offset
    # Assuming Asia server is UTC+8
    asia_offset_cursor = cursor.execute("SELECT offset_hours FROM server_offsets WHERE server = 'asia'").fetchone()
    asia_offset = asia_offset_cursor[0] if asia_offset_cursor else 8
    
    end_time_utc = parse_end_datetime(parts[1], offset_hours=asia_offset)
    if not end_time_utc:
        await message.reply("❌ تنسيق التاريخ والوقت غير صحيح. استخدم الصيغة `YYYY-MM-DD HH:MM:SS`.")
        return

    end_time_str = end_time_utc.strftime("%Y-%m-%d %H:%M:%S")
    cursor.execute("""
        INSERT INTO content (section, name, end_time_asia)
        VALUES (?, ?, ?)
    """, ('events', name, end_time_str))
    conn.commit()
    await message.reply(f"✅ تم إضافة حدث جديد بنجاح: {name}")
    await state.clear()

@dp.message(UpdateContent.waiting_for_asia_time, F.content_type == types.ContentType.TEXT)
async def process_asia_time(message: types.Message, state: FSMContext):
    end_time_str = message.text
    # We will validate and parse this time later in process_photo
    await state.update_data(end_time_asia=end_time_str)
    await message.reply("يرجى إدخال وقت انتهاء سيرفر أوروبا: YYYY-MM-DD HH:MM:SS")
    await state.set_state(UpdateContent.waiting_for_europe_time)

@dp.message(UpdateContent.waiting_for_europe_time, F.content_type == types.ContentType.TEXT)
async def process_europe_time(message: types.Message, state: FSMContext):
    end_time_str = message.text
    await state.update_data(end_time_europe=end_time_str)
    await message.reply("يرجى إدخال وقت انتهاء سيرفر أمريكا: YYYY-MM-DD HH:MM:SS")
    await state.set_state(UpdateContent.waiting_for_america_time)

@dp.message(UpdateContent.waiting_for_america_time, F.content_type == types.ContentType.TEXT)
async def process_america_time(message: types.Message, state: FSMContext):
    end_time_str = message.text
    await state.update_data(end_time_america=end_time_str)
    await message.reply("الآن أرسل صورة مرفقة للمحتوى.")
    await state.set_state(UpdateContent.waiting_for_photo)

@dp.message(UpdateContent.waiting_for_photo, F.content_type == types.ContentType.PHOTO)
async def process_photo(message: types.Message, state: FSMContext):
    data = await state.get_data()
    section = data['section']
    title = data.get('title', '')
    name = data.get('name', '')

    # Get server offsets from the database
    asia_offset_row = cursor.execute("SELECT offset_hours FROM server_offsets WHERE server = 'asia'").fetchone()
    europe_offset_row = cursor.execute("SELECT offset_hours FROM server_offsets WHERE server = 'europe'").fetchone()
    america_offset_row = cursor.execute("SELECT offset_hours FROM server_offsets WHERE server = 'america'").fetchone()
    
    asia_offset = asia_offset_row[0] if asia_offset_row else 8
    europe_offset = europe_offset_row[0] if europe_offset_row else 1
    america_offset = america_offset_row[0] if america_offset_row else -5

    # Parse and convert to UTC based on the offsets
    end_time_asia_utc = parse_end_datetime(data['end_time_asia'], offset_hours=asia_offset)
    end_time_europe_utc = parse_end_datetime(data['end_time_europe'], offset_hours=europe_offset)
    end_time_america_utc = parse_end_datetime(data['end_time_america'], offset_hours=america_offset)

    if not end_time_asia_utc or not end_time_europe_utc or not end_time_america_utc:
        await message.reply("❌ تنسيق التاريخ والوقت غير صحيح في أحد السيرفرات. يرجى البدء من جديد.")
        await state.clear()
        return

    # Convert back to string for database storage (in UTC)
    end_time_asia = end_time_asia_utc.strftime("%Y-%m-%d %H:%M:%S")
    end_time_europe = end_time_europe_utc.strftime("%Y-%m-%d %H:%M:%S")
    end_time_america = end_time_america_utc.strftime("%Y-%m-%d %H:%M:%S")

    photo = message.photo[-1]
    file_id = photo.file_id

    # Check for existing row to UPDATE or INSERT
    cursor.execute("SELECT id FROM content WHERE section = ?", (section,))
    existing_row = cursor.fetchone()

    if existing_row:
        cursor.execute("""
            UPDATE content SET
                title=?,
                name=?,
                end_time_asia=?,
                end_time_europe=?,
                end_time_america=?,
                image_file_id=?
            WHERE section=?
        """, (title, name, end_time_asia, end_time_europe, end_time_america, file_id, section))
    else:
        cursor.execute("""
            INSERT INTO content (section, title, name, end_time_asia, end_time_europe, end_time_america, image_file_id)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (section, title, name, end_time_asia, end_time_europe, end_time_america, file_id))

    conn.commit()

    await message.reply(f"✅ تم تحديث محتوى {section} بنجاح.")
    await state.clear()

@dp.message(UpdateContent.waiting_for_photo, F.content_type != types.ContentType.PHOTO)
async def process_not_photo(message: types.Message):
    await message.reply("❌ الرجاء إرسال صورة فقط.")

# --- User Commands for Showing Content ---

# Unified handler for showing content
@dp.message(Command(
    'the_banner', 
    'banner', 
    'memory_of_chaos', # New command
    'pure_fiction', # New command
    'apocalypse_shadow' # New command
))
@dp.message(F.text.lower().in_([
    'التبنر', 'البنر', 
    'موك', 'بيور', 'شادو' # Arabic short/nicknames
]))
async def cmd_show_content_single(message: types.Message, command: Command = None):
    # Mapping for English commands and Arabic nicknames
    section_map = {
        'the_banner': 'banner',
        'banner': 'banner', 
        'memory_of_chaos': 'memory_of_chaos', 
        'pure_fiction': 'pure_fiction', 
        'apocalypse_shadow': 'apocalypse_shadow',
    }
    
    # Mapping for Arabic user input
    text_to_section_map = {
        'التبنر': 'banner',
        'البنر': 'banner',
        'موك': 'memory_of_chaos',
        'بيور': 'pure_fiction',
        'شادو': 'apocalypse_shadow',
    }

    if command:
        section_key = section_map.get(command.command)
    else:
        section_key = text_to_section_map.get(message.text.lower())

    if not section_key:
        return

    cursor.execute("SELECT title, name, end_time_asia, end_time_europe, end_time_america, image_file_id FROM content WHERE section=?", (section_key,))
    row = cursor.fetchone()

    if not row:
        arabic_section_titles_reply = {
             'memory_of_chaos': 'ذاكرة الفوضى',
             'pure_fiction': 'خيال صرف',
             'apocalypse_shadow': 'ظل نهاية العالم',
             'banner': 'البنر'
         }
        await message.reply(f"لا يوجد محتوى مضاف لقسم {arabic_section_titles_reply.get(section_key, section_key)}.")
        return

    title, name, end_time_asia, end_time_europe, end_time_america, file_id = row

    arabic_section_titles = {
        'memory_of_chaos': 'ذاكرة الفوضى (موك)',
        'pure_fiction': 'خيال صرف (بيور)',
        'apocalypse_shadow': 'ظل نهاية العالم (شادو)',
        'banner': 'البنر'
    }
    arabic_section_title = arabic_section_titles.get(section_key, section_key)

    if title:
        text = f"🔹 **{title} :**\n\n"
    else:
        text = f"🔹 **{arabic_section_title} :**\n\n"

    if section_key == 'banner' and name:
        text += f"**{name}**\n\n"

    times_dict = {
        'end_time_asia': end_time_asia,
        'end_time_europe': end_time_europe,
        'end_time_america': end_time_america
    }

    server_name_map = {
        'end_time_asia': 'اسيا',
        'end_time_europe': 'اوروبا',
        'end_time_america': 'امريكا'
    }

    now_utc = datetime.now(timezone.utc)

    for server_key, end_time_str in times_dict.items():
        if not end_time_str:
            continue

        arabic_server_name = server_name_map.get(server_key, server_key)

        # The stored time is now UTC, so we can replace the timezone directly
        try:
            end_time_utc = datetime.strptime(end_time_str, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
            time_left = time_left_str(end_time_utc, now_utc)

            text += f"⏳الوقت المتبقي سيرفر {arabic_server_name} :\n"
            text += f" ●← {time_left}\n\n"
        except ValueError:
            # Skip if time format is incorrect
            continue

    if file_id:
        await message.reply_photo(photo=file_id, caption=text, parse_mode="Markdown")
    else:
        await message.reply(text, parse_mode="Markdown")

# Unified handler for events
@dp.message(Command('events', 'event'))
@dp.message(F.text.lower().in_(['الاحداث']))
async def cmd_show_events(message: types.Message):
    now_utc = datetime.now(timezone.utc)
    now_str = now_utc.strftime("%Y-%m-%d %H:%M:%S")

    # Delete expired events (based on Asia's time)
    cursor.execute("DELETE FROM content WHERE section='events' AND end_time_asia <= ?", (now_str,))
    conn.commit()

    cursor.execute("SELECT name, end_time_asia FROM content WHERE section='events'")
    events = cursor.fetchall()

    if not events:
        await message.reply("لا يوجد أحداث مضافة حاليًا.")
        return

    text = "📌 **قائمة الأحداث الحالية:**\n\n"
    for i, event in enumerate(events):
        name, end_time_str = event
        
        try:
            end_time_utc = datetime.strptime(end_time_str, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
            time_left = time_left_str(end_time_utc, now_utc)

            text += f"**{i+1}. {name}**\n"
            text += f"⏳الوقت المتبقي\n{time_left}\n"
            text += "---\n"
        except ValueError:
             # Skip event with bad time format
            continue

    await message.reply(text, parse_mode="Markdown")

# Unified handler for deleting events
@dp.message(Command('delevents'))
@dp.message(F.text.lower().in_(['حذف_الاحداث']))
async def cmd_delete_events(message: types.Message):
    if not is_admin(message.from_user.id):
        await message.reply("🚫 ليس لديك صلاحية حذف الأحداث.")
        return

    cursor.execute("DELETE FROM content WHERE section='events'")
    conn.commit()
    await message.reply("✅ تم حذف جميع الأحداث بنجاح.")

# New handler for the custom 'الاوامر' command
@dp.message(F.text.lower().in_(['الاوامر']))
async def cmd_custom_commands(message: types.Message):
    await message.reply(
        "اوامر بوت Honkai Star Rail:\n\n"
        "/the_banner البنر او التبنر\n"
        "/memory_of_chaos موك\n"
        "/pure_fiction بيور\n"
        "/apocalypse_shadow شادو\n"
        "/events الاحداث"
    )

# Unified handler for adding admin
@dp.message(Command('addadmin'))
@dp.message(F.text.lower().startswith('اضافة_مشرف'))
async def cmd_addadmin(message: types.Message, command: Command=None):
    if message.from_user.id != OWNER_ID:
        await message.reply("🚫 فقط المالك يمكنه إضافة مشرفين.")
        return

    if command and command.args:
        args = command.args.split()
    else:
        args = message.text.split()[1:]

    if not args:
        await message.reply("يرجى كتابة معرف المستخدم لإضافته كمشرف.\nمثال:\n/addadmin 123456789")
        return
    try:
        new_id = int(args[0])
        cursor.execute("INSERT OR IGNORE INTO admins (user_id) VALUES (?)", (new_id,))
        conn.commit()
        await message.reply(f"✅ تم إضافة المستخدم {new_id} كمشرف.")
    except (ValueError, IndexError):
        await message.reply("❌ حدث خطأ أثناء الإضافة. يرجى التأكد من أن المعرف هو رقم صحيح.")

# Unified handler for removing admin
@dp.message(Command('removeadmin'))
@dp.message(F.text.lower().startswith('ازالة_مشرف'))
async def cmd_removeadmin(message: types.Message, command: Command=None):
    if message.from_user.id != OWNER_ID:
        await message.reply("🚫 فقط المالك يمكنه إزالة المشرفين.")
        return

    if command and command.args:
        args = command.args.split()
    else:
        args = message.text.split()[1:]

    if not args:
        await message.reply("يرجى كتابة معرف المستخدم لإزالته من المشرفين.\nمثال:\n/removeadmin 123456789")
        return
    try:
        rem_id = int(args[0])
        if rem_id == OWNER_ID:
            await message.reply("🚫 لا يمكن إزالة المالك نفسه.")
            return
        cursor.execute("DELETE FROM admins WHERE user_id = ?", (rem_id,))
        conn.commit()
        await message.reply(f"✅ تم إزالة المستخدم {rem_id} من المشرفين.")
    except (ValueError, IndexError):
        await message.reply("❌ حدث خطأ أثناء الحذف. يرجى التأكد من أن المعرف هو رقم صحيح.")

# Unified handler for start/help message
@dp.message(Command('start', 'help'))
@dp.message(F.text.lower().in_(['بدء']))
async def cmd_start(message: types.Message):
    await message.reply(
        "مرحبًا! أنا بوت مواعيد Honkai Star Rail.\n"
        "الأوامر:\n"
        "/the_banner البنر أو التبـنر - عرض البنر الحالي\n"
        "/events أو الاحداث - عرض الأحداث\n"
        "/memory_of_chaos أو موك - عرض موعد ذاكرة الفوضى\n"
        "/pure_fiction أو بيور - عرض موعد خيال صرف\n"
        "/apocalypse_shadow أو شادو - عرض موعد ظل نهاية العالم\n\n"
        "للمشرفين:\n"
        "setbanner أو setbanner_ar - تحديث البنر (يرسل نص ثم صورة)\n"
        "setevents أو setevents_ar - إضافة حدث جديد (يرسل نص فقط)\n"
        "delevents أو حذف_الاحداث - حذف جميع الأحداث (للمشرفين)\n"
        "setmemory_of_chaos أو setmemory_of_chaos_ar - تحديث ذاكرة الفوضى (يرسل نص ثم صورة)\n"
        "setpure_fiction أو setpure_fiction_ar - تحديث خيال صرف (يرسل نص ثم صورة)\n"
        "setapocalypse_shadow أو setapocalypse_shadow_ar - تحديث ظل نهاية العالم (يرسل نص ثم صورة)\n\n"
        "لإضافة/حذف مشرفين:\n"
        "addadmin [user_id] أو اضافة_مشرف [user_id]\n"
        "removeadmin [user_id] أو ازالة_مشرف [user_id]"
    )

async def main():
    print("بوت Honkai Star Rail شغال...")
    await dp.start_polling(bot)

if __name__ == "__main__":
    # Close the database connection when the bot stops
    try:
        asyncio.run(main())
    finally:
        conn.close()
        print("تم إغلاق اتصال قاعدة البيانات.")