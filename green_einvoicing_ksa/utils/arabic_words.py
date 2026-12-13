"""Amounts in Arabic words (ported from the Daftra template's JavaScript)."""

UNITS = ["", "واحد", "اثنان", "ثلاثة", "أربعة", "خمسة", "ستة", "سبعة", "ثمانية", "تسعة", "عشرة", "أحد عشر",
         "اثنا عشر", "ثلاثة عشر", "أربعة عشر", "خمسة عشر", "ستة عشر", "سبعة عشر", "ثمانية عشر", "تسعة عشر"]
TENS = ["", "", "عشرون", "ثلاثون", "أربعون", "خمسون", "ستون", "سبعون", "ثمانون", "تسعون"]
HUNDREDS = ["", "مئة", "مائتان", "ثلاثمائة", "أربعمائة", "خمسمائة", "ستمائة", "سبعمائة", "ثمانمائة", "تسعمائة"]
SINGULAR = ["", "ألف", "مليون", "مليار", "تريليون", "كوادريليون"]
DUAL = ["", "ألفان", "مليونان", "ملياران", "تريليونان", "كوادريليونان"]
PLURAL = ["", "آلاف", "ملايين", "مليارات", "تريليونات", "كوادريليونات"]


def _below_thousand(triplet):
	part = ""
	hundreds, rest = divmod(triplet, 100)
	if hundreds:
		part += HUNDREDS[hundreds]
	if rest:
		if part:
			part += " و"
		if rest < 20:
			part += UNITS[rest]
		else:
			tens, units = divmod(rest, 10)
			if units:
				part += UNITS[units] + " و"
			part += TENS[tens]
	return part


def number_to_words(number):
	number = int(number)
	if number == 0:
		return "صفر"
	words, scale = "", 0
	while number > 0:
		triplet, number = number % 1000, number // 1000
		if triplet:
			if not scale:
				part = _below_thousand(triplet)
			elif triplet == 1:
				part = SINGULAR[scale]
			elif triplet == 2:
				part = DUAL[scale]
			elif 3 <= triplet <= 10:
				part = f"{_below_thousand(triplet)} {PLURAL[scale]}"
			else:
				part = f"{_below_thousand(triplet)} {SINGULAR[scale]}"
			words = f"{part} و{words}" if words else part
		scale += 1
	return words


def amount_in_words(amount, currency="SAR"):
	"""e.g. 1262.92 -> 'ألف ومئتان ... ريال و ... هللة فقط'"""
	amount = round(abs(float(amount)), 2)
	whole, fraction = int(amount), int(round((amount - int(amount)) * 100))
	major, minor = ("ريال", "هللة") if currency == "SAR" else (currency, "")
	text = f"{number_to_words(whole)} {major}"
	if fraction and minor:
		text += f" و{number_to_words(fraction)} {minor}"
	return text + " فقط"
