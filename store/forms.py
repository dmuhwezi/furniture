import re
from datetime import timedelta

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator
from django.utils import timezone

from .models import (
    CustomerProfile,
    DeliveryIssue,
    DeliveryZone,
    Order,
    Product,
    ProductCustomizationOption,
    PromotionCampaign,
    StoreSettings,
)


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
    promotion_code = forms.CharField(
        required=False,
        max_length=32,
        label="Promotion code",
        widget=forms.TextInput(
            attrs={"autocomplete": "off", "placeholder": "Enter a discount code"}
        ),
    )
    points_to_redeem = forms.IntegerField(
        required=False,
        min_value=0,
        initial=0,
        label="Reward points to use (1 point = UGX 1)",
    )

    def __init__(self, *args, user=None, **kwargs):
        bound_data = kwargs.get("data")
        if bound_data is None and args:
            bound_data = args[0]
        if bound_data is not None:
            bound_data = bound_data.copy()
            bound_data.setdefault(
                "payment_method", Order.PaymentMethod.CASH_ON_DELIVERY
            )
            bound_data.setdefault(
                "delivery_option", Order.DeliveryOption.DELIVERY
            )
            if "data" in kwargs:
                kwargs["data"] = bound_data
            elif args:
                args = (bound_data, *args[1:])
        super().__init__(*args, **kwargs)
        self.user = user
        store_settings = StoreSettings.current()
        self.fields["phone"].required = True
        self.fields["payment_method"].choices = Order.PaymentMethod.choices
        delivery_fee = store_settings.delivery_fee if store_settings else 0
        installation_fee = store_settings.installation_fee if store_settings else 0
        packaging_fee = (
            store_settings.packaging_removal_fee if store_settings else 0
        )
        zones = DeliveryZone.objects.filter(active=True)
        self.fields["delivery_zone"].queryset = zones
        self.fields["delivery_zone"].required = zones.exists()
        if zones.exists():
            self.fields["delivery_zone"].help_text = (
                "Choose the delivery area for an estimate based on distance and furniture size."
            )
        else:
            self.fields["delivery_zone"].help_text = (
                "Delivery zones are being configured. The current standard delivery fee will apply."
            )
        self.fields["delivery_option"].choices = [
            (
                Order.DeliveryOption.DELIVERY,
                "Standard delivery",
            ),
            (
                Order.DeliveryOption.DELIVERY_INSTALLATION,
                f"Delivery and installation — installation UGX {installation_fee:,.0f}",
            ),
            (
                Order.DeliveryOption.DELIVERY_INSTALLATION_PACKAGING,
                "Delivery, installation, and packaging removal "
                f"— services UGX {installation_fee + packaging_fee:,.0f}",
            ),
        ]
        self.fields["requested_delivery_date"].required = True
        self.fields["requested_delivery_date"].widget = forms.DateInput(
            attrs={
                "type": "date",
                "min": (timezone.localdate() + timedelta(days=1)).isoformat(),
            }
        )
        self.fields["requested_delivery_date"].help_text = (
            "Choose a preferred delivery date. The store will confirm availability."
        )
        self.fields["difficult_access"].label = (
            "My delivery location has difficult access (stairs or restricted vehicle access)"
        )
        self.fields["points_to_redeem"].help_text = (
            "Earn 1 point for every UGX 100 spent. Points are added after a paid order is delivered."
        )
        profile = (
            CustomerProfile.objects.filter(user=user).first()
            if user and user.is_authenticated
            else None
        )
        points_balance = profile.points_balance if profile else 0
        self.fields["points_to_redeem"].help_text += (
            f" Your available balance is {points_balance} points."
        )
        if user:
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

    def clean_requested_delivery_date(self):
        requested_date = self.cleaned_data["requested_delivery_date"]
        if requested_date <= timezone.localdate():
            raise ValidationError("Choose a delivery date from tomorrow onward.")
        return requested_date

    def clean_promotion_code(self):
        code = self.cleaned_data["promotion_code"].strip().upper()
        if not code:
            return None
        campaign = PromotionCampaign.objects.filter(code__iexact=code).first()
        now = timezone.now()
        if not (
            campaign
            and campaign.active
            and campaign.starts_at <= now
            and (campaign.ends_at is None or campaign.ends_at > now)
        ):
            raise ValidationError("This promotion code is not currently valid.")
        return campaign

    def clean_points_to_redeem(self):
        points = self.cleaned_data.get("points_to_redeem") or 0
        profile = (
            CustomerProfile.objects.filter(user=self.user).first()
            if self.user and self.user.is_authenticated
            else None
        )
        available_points = profile.points_balance if profile else 0
        if points > available_points:
            raise ValidationError(
                f"You can redeem up to {available_points} available points."
            )
        return points

    def clean(self):
        cleaned_data = super().clean()
        payment_method = cleaned_data.get("payment_method")
        store_settings = StoreSettings.current()
        if payment_method == Order.PaymentMethod.MTN_MOBILE_MONEY and not (
            store_settings and store_settings.mtn_payment_number
        ):
            self.add_error(
                "payment_method",
                "MTN Mobile Money is not configured yet. Please choose another payment method.",
            )
        elif payment_method == Order.PaymentMethod.AIRTEL_MONEY and not (
            store_settings and store_settings.airtel_payment_number
        ):
            self.add_error(
                "payment_method",
                "Airtel Money is not configured yet. Please choose another payment method.",
            )
        return cleaned_data

    class Meta:
        model = Order
        fields = [
            "customer_name",
            "email",
            "phone",
            "address",
            "delivery_zone",
            "requested_delivery_date",
            "difficult_access",
            "payment_method",
            "delivery_option",
        ]
        widgets = {
            "address": forms.Textarea(attrs={"rows": 4}),
            "difficult_access": forms.CheckboxInput(),
        }


class PaymentReferenceForm(forms.Form):
    reference = forms.CharField(
        max_length=100,
        label="Mobile Money transaction reference",
        widget=forms.TextInput(
            attrs={
                "autocomplete": "off",
                "placeholder": "Enter the transaction ID from your receipt",
            }
        ),
    )

    def __init__(self, *args, order, **kwargs):
        super().__init__(*args, **kwargs)
        self.order = order

    def clean_reference(self):
        reference = self.cleaned_data["reference"].strip()
        if Order.objects.filter(payment_reference__iexact=reference).exclude(
            pk=self.order.pk
        ).exists():
            raise ValidationError("This transaction reference has already been submitted.")
        return reference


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


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleFileField(forms.FileField):
    widget = MultipleFileInput

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.validators.append(FileExtensionValidator(["jpg", "jpeg", "png", "webp"]))

    def clean(self, data, initial=None):
        if not data:
            return []
        if not isinstance(data, (list, tuple)):
            data = [data]
        return [super().clean(file, initial) for file in data]


class DeliveryIssueForm(forms.ModelForm):
    photos = MultipleFileField(
        required=False,
        label="Evidence photos",
        widget=MultipleFileInput(
            attrs={"accept": "image/jpeg,image/png,image/webp"}
        ),
    )

    class Meta:
        model = DeliveryIssue
        fields = ["reason", "description", "requested_delivery_date"]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 4}),
            "requested_delivery_date": forms.DateInput(
                attrs={
                    "type": "date",
                    "min": (timezone.localdate() + timedelta(days=1)).isoformat(),
                }
            ),
        }

    def clean_requested_delivery_date(self):
        requested_date = self.cleaned_data.get("requested_delivery_date")
        if requested_date and requested_date <= timezone.localdate():
            raise ValidationError("Choose a reschedule date from tomorrow onward.")
        return requested_date


class ProductCustomizationForm(forms.Form):
    quantity = forms.IntegerField(
        min_value=1,
        widget=forms.NumberInput(attrs={"min": 1}),
    )
    custom_details = forms.CharField(
        required=False,
        max_length=1000,
        label="Extra details",
        widget=forms.Textarea(
            attrs={
                "rows": 3,
                "placeholder": "Tell us anything else about the furniture you want.",
            }
        ),
    )

    customization_kinds = (
        (ProductCustomizationOption.Kind.COLOR, "Color"),
        (ProductCustomizationOption.Kind.MATERIAL, "Material"),
        (ProductCustomizationOption.Kind.STYLE, "Style"),
    )

    def __init__(self, *args, product, **kwargs):
        super().__init__(*args, **kwargs)
        self.product = product
        self.customizations = {}
        self.requires_quote = False
        self.customization_groups = []

        for kind, label in self.customization_kinds:
            values = ProductCustomizationOption.objects.filter(
                product=product, kind=kind
            ).values_list("value", flat=True)
            choices = [("", "No preference")]
            choices.extend((value, value) for value in values)
            choices.append(("__custom__", "Other / request a custom quote"))
            self.fields[kind] = forms.ChoiceField(
                required=False,
                label=label,
                choices=choices,
                widget=forms.Select(
                    attrs={"class": "form-control", "data-custom-select": kind}
                ),
            )
            self.fields[f"{kind}_custom"] = forms.CharField(
                required=False,
                max_length=100,
                label=f"Custom {label.lower()}",
                widget=forms.TextInput(
                    attrs={
                        "class": "form-control",
                        "placeholder": f"Describe your preferred {label.lower()}",
                        "data-custom-input": kind,
                    }
                ),
            )
            self.customization_groups.append(
                {
                    "kind": kind,
                    "label": label,
                    "choice": self[kind],
                    "custom": self[f"{kind}_custom"],
                }
            )

        self.order_fields(
            [
                "color",
                "color_custom",
                "material",
                "material_custom",
                "style",
                "style_custom",
                "quantity",
                "custom_details",
            ]
        )
        self.fields["quantity"].widget.attrs["class"] = "form-control"
        self.fields["custom_details"].widget.attrs["class"] = "form-control"

    def clean(self):
        cleaned_data = super().clean()
        self.customizations = {}
        self.requires_quote = False

        for kind, label in self.customization_kinds:
            selected = cleaned_data.get(kind, "")
            custom_value = cleaned_data.get(f"{kind}_custom", "").strip()
            if selected == "__custom__":
                if not custom_value:
                    self.add_error(
                        f"{kind}_custom",
                        f"Describe the custom {label.lower()} you want.",
                    )
                else:
                    self.customizations[label] = custom_value
                    self.requires_quote = True
            elif custom_value:
                self.add_error(
                    f"{kind}_custom",
                    f"Choose the custom option before entering a {label.lower()}.",
                )
            elif selected:
                self.customizations[label] = selected

        if cleaned_data.get("custom_details", "").strip():
            self.requires_quote = True
        return cleaned_data


class CustomQuoteForm(forms.Form):
    quoted_unit_price = forms.DecimalField(
        min_value=1,
        max_digits=12,
        decimal_places=0,
        label="Quoted price per item (UGX)",
    )
