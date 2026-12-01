from datetime import date

from django.utils import timezone
from rest_framework import serializers

from apps.data_requests.models import DataRequest
from apps.datasets.models import Dataset
from apps.datasets.serializers import DatasetMiniSerializer


class CreateRequestSerializer(serializers.ModelSerializer):
    dataset_id = serializers.PrimaryKeyRelatedField(
        source="dataset", queryset=Dataset.objects.all()
    )
    purpose = serializers.CharField(min_length=10)
    # Both dates are required so we always know which period to prepare.
    date_range_from = serializers.DateField(error_messages={"required": "Please choose a start date."})
    date_range_to = serializers.DateField(error_messages={"required": "Please choose an end date."})
    requester_category = serializers.ChoiceField(
        choices=DataRequest.Category.choices,
        error_messages={"required": "Please choose your researcher category."})
    terms_accepted = serializers.BooleanField(
        write_only=True, error_messages={"required": "Please accept the data use terms to submit a request."})

    class Meta:
        model = DataRequest
        fields = ["dataset_id", "purpose", "requester_category", "date_range_from", "date_range_to", "terms_accepted"]

    def validate_purpose(self, value):
        return value.strip()

    def validate_terms_accepted(self, value):
        if not value:
            raise serializers.ValidationError("Please accept the data use terms to submit a request.")
        return value

    def validate(self, attrs):
        start, end = attrs["date_range_from"], attrs["date_range_to"]
        if end < start:
            raise serializers.ValidationError({"date_range_to": "The end date can't be before the start date."})
        if start > date.today():
            raise serializers.ValidationError({"date_range_from": "The start date can't be in the future."})
        return attrs

    def create(self, validated_data):
        validated_data.pop("terms_accepted")
        # Stored as YYYY-MM-DD text, as before.
        validated_data["date_range_from"] = validated_data["date_range_from"].isoformat()
        validated_data["date_range_to"] = validated_data["date_range_to"].isoformat()
        validated_data["terms_accepted_at"] = timezone.now()
        return super().create(validated_data)


class DataRequestSerializer(serializers.ModelSerializer):
    dataset = DatasetMiniSerializer(read_only=True)

    class Meta:
        model = DataRequest
        fields = [
            "id",
            "purpose",
            "requester_category",
            "date_range_from",
            "date_range_to",
            "status",
            "admin_note",
            "archived",
            "terms_accepted_at",
            "created_at",
            "dataset",
        ]
        read_only_fields = fields


class RequesterMiniSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    name = serializers.CharField()
    email = serializers.EmailField()
    institution = serializers.CharField(allow_null=True)


class AdminDataRequestSerializer(DataRequestSerializer):
    user = RequesterMiniSerializer(read_only=True)

    class Meta(DataRequestSerializer.Meta):
        fields = DataRequestSerializer.Meta.fields + ["user"]
        read_only_fields = fields


class UpdateRequestStatusSerializer(serializers.ModelSerializer):
    class Meta:
        model = DataRequest
        fields = ["status", "admin_note"]


class ArchiveRequestSerializer(serializers.ModelSerializer):
    class Meta:
        model = DataRequest
        fields = ["archived"]
