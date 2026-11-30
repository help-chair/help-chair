from rest_framework import serializers

from ..models import BusinessService, Impact, Priority, PriorityMatrix, ServiceImportance, Urgency


class BusinessServiceConfigSerializer(serializers.ModelSerializer):
    code = serializers.SlugField(max_length=50, required=False, validators=[])
    description = serializers.CharField(required=False, allow_blank=True, default="")
    importance = serializers.ChoiceField(choices=ServiceImportance.choices)
    is_active = serializers.BooleanField(required=False, default=True)
    owner_department_ref = serializers.CharField(
        max_length=64, required=False, allow_blank=True, allow_null=True, default=""
    )

    class Meta:
        model = BusinessService
        fields = [
            "id",
            "code",
            "name",
            "description",
            "importance",
            "owner_department_ref",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate_code(self, value):
        if self.instance is not None and value != self.instance.code:
            raise serializers.ValidationError("El código del servicio no se puede modificar.")
        return value

    def validate_owner_department_ref(self, value):
        return value or ""

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if not instance.owner_department_ref:
            data["owner_department_ref"] = None
        return data


class BusinessServiceConfigCreateSerializer(BusinessServiceConfigSerializer):
    code = serializers.SlugField(max_length=50, required=True, validators=[])
    name = serializers.CharField(max_length=120)
    importance = serializers.ChoiceField(choices=ServiceImportance.choices)


class BusinessServiceConfigPageSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True, required=False)
    previous = serializers.URLField(allow_null=True, required=False)
    results = BusinessServiceConfigSerializer(many=True)


class BusinessServiceConfigPatchSerializer(BusinessServiceConfigSerializer):
    code = serializers.SlugField(max_length=50, required=False, validators=[])
    name = serializers.CharField(max_length=120, required=False)
    importance = serializers.ChoiceField(choices=ServiceImportance.choices, required=False)
    is_active = serializers.BooleanField(required=False)


class BusinessServiceConfigPutSerializer(BusinessServiceConfigSerializer):
    name = serializers.CharField(max_length=120)
    importance = serializers.ChoiceField(choices=ServiceImportance.choices)
    is_active = serializers.BooleanField()


class PriorityMatrixCellSerializer(serializers.ModelSerializer):
    impact = serializers.ChoiceField(choices=Impact.choices)
    urgency = serializers.ChoiceField(choices=Urgency.choices)
    priority = serializers.ChoiceField(choices=Priority.choices)

    class Meta:
        model = PriorityMatrix
        fields = ["impact", "urgency", "priority"]


class PriorityMatrixCellUpdateSerializer(serializers.Serializer):
    priority = serializers.ChoiceField(choices=Priority.choices)


class PriorityMatrixPageSerializer(serializers.Serializer):
    items = PriorityMatrixCellSerializer(many=True, min_length=9, max_length=9)
