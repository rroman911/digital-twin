"""Financial projections built from the same complete shift snapshots as comparison."""
from decimal import Decimal, ROUND_HALF_UP

from django import forms


DEFAULT_SHIFTS = 22
FIELDS = ("month_shifts", "month_staff", "month_other", "month_investment")
CENT = Decimal(".01")


def decimal_amount(value):
    return Decimal(str(value))


def money(value):
    return decimal_amount(value).quantize(CENT, rounding=ROUND_HALF_UP)


class MoneyInput(forms.DecimalField):
    def __init__(self, label):
        super().__init__(label=label, required=False, min_value=0,
                         max_value=10**12, max_digits=15, decimal_places=2,
                         widget=forms.TextInput(attrs={"inputmode": "decimal", "maxlength": 16,
                                                       "placeholder": "0"}))

    def to_python(self, value):
        if isinstance(value, str):
            value = value.strip().replace(",", ".")
        return super().to_python(value)


class MonthForm(forms.Form):
    month_shifts = forms.IntegerField(label="Смен в месяц", min_value=1, max_value=93)
    month_staff = MoneyInput("Доп. затраты на персонал, ₽/мес.")
    month_other = MoneyInput("Другие регулярные затраты, ₽/мес.")
    month_investment = MoneyInput("Разовые вложения, ₽")


def month_form(data, comparison=False, saved=None):
    fields = FIELDS if comparison else FIELDS[:1]
    provided = any(key in data for key in fields)
    bound = {key: data.get(key, "") for key in fields} if provided else None
    if bound is not None and not any(key in data for key in fields[:1]):
        bound["month_shifts"] = DEFAULT_SHIFTS
    form = MonthForm(bound, initial={"month_shifts": DEFAULT_SHIFTS, **(saved or {})})
    if not comparison:
        for key in FIELDS[1:]:
            del form.fields[key]
    return form


def month_values(form):
    if form.is_bound:
        return form.cleaned_data if form.is_valid() else None
    data = MonthForm(form.initial)
    return data.cleaned_data if data.is_valid() else None


def monthly_shift_projection(result, shifts):
    keys = ("accepted", "cost", "revenue", "profit")
    if any(result.get(key) is None for key in keys):
        return None
    return {"accepted": result["accepted"] * shifts,
            **{key: money(decimal_amount(result[key]) * shifts) for key in keys[1:]}}


def monthly_comparison(base_result, new_result, inputs):
    shifts = inputs["month_shifts"]
    base = monthly_shift_projection(base_result, shifts)
    variant = monthly_shift_projection(new_result, shifts)
    if base is None or variant is None:
        return None
    staff, other, investment = (money(inputs[key] or 0) for key in FIELDS[1:])
    recurring = staff + other
    net_variant = variant["profit"] - recurring
    effect = net_variant - base["profit"]
    return {
        "base": base, "variant": variant, "shifts": shifts,
        "staff": staff, "other": other, "recurring": recurring, "investment": investment,
        "net_variant": net_variant, "total_variant_cost": variant["cost"] + recurring,
        "effect": effect, "first_month": effect - investment,
        "payback": ((investment / effect).quantize(Decimal(".01"), rounding=ROUND_HALF_UP)
                    if investment > 0 and effect > 0 else None),
        "has_costs": any(inputs.get(key) is not None for key in FIELDS[1:]),
    }


def stored_month_inputs(inputs):
    return {key: str(inputs[key]) for key in FIELDS if inputs.get(key) is not None}


def comparison_month_context(data, base, result, *, saved=None, allowed=True):
    form = month_form(data, comparison=True, saved=saved)
    values = month_values(form)
    projection = monthly_comparison(base, result, values) if allowed and values else None
    return {"month_form": form, "month": projection, "month_allowed": allowed}
