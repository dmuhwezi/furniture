import re

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError

from .models import CustomerProfile, Order, Product


def normalize_phone_number(value):
    compact = re.sub(r"[\s().-]", "", value.strip())
    if compact.startswith("+"):
        digits = compact[1:]
    else:
        digits = re.sub(r"\D", "", compact)
        if digits.startswith("00"):
            digits = digits[2:]
        elif len(digits) == 10 and digits.startswith("0"):
            digits = "256" + digits[1:]
        elif len(digits) == 9:
            digits = "256" + digits
    if not digits.isascii() or not digits.isdigit() or not 8 <= len(digits) <= 15:
        raise ValidationError("Enter a valid phone number, including its country code.")
    return f"+{digits}"


class CustomerRegistrationForm(forms.Form):
    full_name = forms.CharField(max_length=150, label="Full name")
    email = forms.EmailField(max_length=150)
    phone = forms.CharField(max_length=32)
    password1 = forms.CharField(
        label="Password", strip=False, widget=forms.PasswordInput
    )
    password2 = forms.CharField(
        label="Confirm password", strip=False, widget=forms.PasswordInput
    )

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        user_model = get_user_model()
        if (
            user_model.objects.filter(email__iexact=email).exists()
            or user_model.objects.filter(username__iexact=email).exists()
        ):
            raise ValidationError("An account with this email already exists.")
        return email

    def clean_phone(self):
        phone = normalize_phone_number(self.cleaned_data["phone"])
        if CustomerProfile.objects.filter(phone=phone).exists():
            raise ValidationError("An account with this phone number already exists.")
        return phone

    def clean(self):
        cleaned_data = super().clean()
        password = cleaned_data.get("password1")
        if password and password != cleaned_data.get("password2"):
            self.add_error("password2", "The passwords do not match.")
        elif password and cleaned_data.get("email") and cleaned_data.get("full_name"):
            user_model = get_user_model()
            candidate = user_model(
                username=cleaned_data["email"],
                email=cleaned_data["email"],
                first_name=cleaned_data["full_name"],
            )
            try:
                validate_password(password, user=candidate)
            except ValidationError as error:
                self.add_error("password1", error)
        return cleaned_data

    def save(self):
        cleaned_data = self.cleaned_data
        user = get_user_model().objects.create_user(
            username=cleaned_data["email"],
            email=cleaned_data["email"],
            first_name=cleaned_data["full_name"],
            password=cleaned_data["password1"],
        )
        CustomerProfile.objects.create(user=user, phone=cleaned_data["phone"])
        return user


class CustomerAuthenticationForm(AuthenticationForm):
    username = forms.EmailField(
        label="Email",
        widget=forms.EmailInput(attrs={"autocomplete": "email"}),
    )

    def clean_username(self):
        return self.cleaned_data["username"].strip().lower()


class CheckoutForm(forms.ModelForm):
    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["phone"].required = True
        if user:
            profile = getattr(user, "customer_profile", None)
            defaults = {
                "customer_name": user.get_full_name() or user.email,
                "email": user.email,
                "phone": profile.phone if profile else "",
            }
            for field, value in defaults.items():
                if value and not self.initial.get(field):
                    self.initial[field] = value

    def clean_phone(self):
        return normalize_phone_number(self.cleaned_data["phone"])

    class Meta:
        model = Order
        fields = ["customer_name", "email", "phone", "address"]
        widgets = {
            "address": forms.Textarea(attrs={"rows": 4}),
        }


class SupportConversationForm(forms.Form):
    product = forms.ModelChoiceField(
        queryset=Product.objects.filter(available=True),
        required=False,
        empty_label="General question",
    )
    subject = forms.CharField(max_length=180)
    message = forms.CharField(
        max_length=4000, widget=forms.Textarea(attrs={"rows": 5})
    )


class SupportReplyForm(forms.Form):
    message = forms.CharField(
        max_length=4000, widget=forms.Textarea(attrs={"rows": 4})
    )
