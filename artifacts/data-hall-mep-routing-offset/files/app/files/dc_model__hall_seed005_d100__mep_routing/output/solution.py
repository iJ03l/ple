#!/usr/bin/env python3
import sys
import os
import ifcopenshell
import ifcopenshell.validate
import ifcopenshell.util.unit as uu
import numpy as np
import json
import logging

def create_model(filename="output/model.ifc"):
    m = ifcopenshell.file(schema="IFC4")
    
    # Units: Millimetres (Length = METRE with prefix MILLI -> scale 0.001)
    unit_assignment = m.create_entity('IfcUnitAssignment', Units=[
        m.create_entity('IfcSIUnit', UnitType='LENGTHUNIT', Name='METRE', Prefix='MILLI'),
        m.create_entity('IfcSIUnit', UnitType='PLANEANGLEUNIT', Name='RADIAN')
    ])
    
    project = m.create_entity("IfcProject",
        GlobalId=ifcopenshell.guid.new(),
        Name="Data Hall DC Model Hall Seed005",
        UnitsInContext=unit_assignment
    )
    
    site = m.create_entity("IfcSite", GlobalId=ifcopenshell.guid.new(), Name="Data Center Site")
    building = m.create_entity("IfcBuilding", GlobalId=ifcopenshell.guid.new(), Name="Data Hall Building")
    storey = m.create_entity("IfcBuildingStorey", GlobalId=ifcopenshell.guid.new(), Name="Data Hall Storey", Elevation=0.0)
    
    # Spatial containment
    m.create_entity("IfcRelAggregates", GlobalId=ifcopenshell.guid.new(), RelatingObject=project, RelatedObjects=[site])
    m.create_entity("IfcRelAggregates", GlobalId=ifcopenshell.guid.new(), RelatingObject=site, RelatedObjects=[building])
    m.create_entity("IfcRelAggregates", GlobalId=ifcopenshell.guid.new(), RelatingObject=building, RelatedObjects=[storey])
    
    # Geometric representation context
    world_coordinate_system = m.create_entity("IfcAxis2Placement3D",
        Location=m.create_entity("IfcCartesianPoint", Coordinates=[0.0, 0.0, 0.0]),
        Axis=m.create_entity("IfcDirection", DirectionRatios=[0.0, 0.0, 1.0]),
        RefDirection=m.create_entity("IfcDirection", DirectionRatios=[1.0, 0.0, 0.0])
    )
    context = m.create_entity("IfcGeometricRepresentationContext",
        ContextIdentifier="Model",
        ContextType="Model",
        CoordinateSpaceDimension=3,
        Precision=1.000E-5,
        WorldCoordinateSystem=world_coordinate_system
    )
    
    sub_context = m.create_entity("IfcGeometricRepresentationSubContext",
        ContextIdentifier="Body",
        ContextType="Model",
        ParentContext=context,
        TargetView="MODEL_VIEW"
    )
    
    def create_placement(x, y, z):
        point = m.create_entity("IfcCartesianPoint", Coordinates=[float(x), float(y), float(z)])
        dir1 = m.create_entity("IfcDirection", DirectionRatios=[0.0, 0.0, 1.0])
        dir2 = m.create_entity("IfcDirection", DirectionRatios=[1.0, 0.0, 0.0])
        placement = m.create_entity("IfcAxis2Placement3D", Location=point, Axis=dir1, RefDirection=dir2)
        return m.create_entity("IfcLocalPlacement", PlacementRelTo=None, RelativePlacement=placement)

    def create_box_representation(dx, dy, dz):
        profile = m.create_entity("IfcRectangleProfileDef", ProfileType="AREA", ProfileName="RectProf", XDim=float(dx), YDim=float(dy))
        extrusion_placement = m.create_entity("IfcAxis2Placement3D",
            Location=m.create_entity("IfcCartesianPoint", Coordinates=[0.0, 0.0, 0.0]),
            Axis=m.create_entity("IfcDirection", DirectionRatios=[0.0, 0.0, 1.0]),
            RefDirection=m.create_entity("IfcDirection", DirectionRatios=[1.0, 0.0, 0.0])
        )
        solid = m.create_entity("IfcExtrudedAreaSolid", SweptArea=profile, Position=extrusion_placement, ExtrudedDirection=m.create_entity("IfcDirection", DirectionRatios=[0.0, 0.0, 1.0]), Depth=float(dz))
        shape_repr = m.create_entity("IfcShapeRepresentation", ContextOfItems=sub_context, RepresentationIdentifier="Body", RepresentationType="SweptSolid", Items=[solid])
        return m.create_entity("IfcProductDefinitionShape", Representations=[shape_repr])

    elements = []
    
    # 1. Structural Columns
    column_positions = [
        (3525, 6000), (10725, 6000), (17925, 6000),
        (3525, 13200), (10725, 13200), (17925, 13200),
        (3525, 20400), (10725, 20400), (17925, 20400)
    ]
    col_shape = create_box_representation(600.0, 600.0, 3650.0)
    for i, (cx, cy) in enumerate(column_positions):
        col_placement = create_placement(cx, cy, -600.0)
        col = m.create_entity("IfcColumn",
            GlobalId=ifcopenshell.guid.new(),
            Name=f"Column-{i+1}",
            ObjectType="StructuralColumn",
            ObjectPlacement=col_placement,
            Representation=col_shape
        )
        elements.append(col)

    # 2. Cabinets (94 cabinets across Rows A, B, C, D)
    rack_configs = [
        ("A", 3000, 4000, 26, 600, 1200, 2000),
        ("B", 3000, 9000, 21, 600, 1070, 2000),
        ("C", 3000, 14000, 20, 600, 1200, 2000),
        ("D", 3000, 19000, 27, 600, 1070, 2000),
    ]
    rack_shape_cache = {}
    for row_name, start_x, start_y, count, width, depth, height in rack_configs:
        key = (width, depth, height)
        if key not in rack_shape_cache:
            rack_shape_cache[key] = create_box_representation(width, depth, height)
        r_shape = rack_shape_cache[key]
        
        for idx in range(count):
            rx = start_x + idx * (width + 100.0)
            ry = start_y
            r_placement = create_placement(rx, ry, 0.0)
            rack = m.create_entity("IfcFurniture",
                GlobalId=ifcopenshell.guid.new(),
                Name=f"RACK-{row_name}{idx+1:02d}",
                ObjectType="Rack",
                ObjectPlacement=r_placement,
                Representation=r_shape
            )
            elements.append(rack)

    # 3. PDUs (4 PDUs)
    pdu_shape = create_box_representation(762.0, 813.0, 1959.0)
    pdu_positions = [(22000, 5000), (22000, 10000), (22000, 15000), (22000, 20000)]
    for i, (px, py) in enumerate(pdu_positions):
        p_placement = create_placement(px, py, 0.0)
        pdu = m.create_entity("IfcElectricDistributionBoard",
            GlobalId=ifcopenshell.guid.new(),
            Name=f"PDU-{i+1:02d}",
            ObjectType="PDU",
            ObjectPlacement=p_placement,
            Representation=pdu_shape
        )
        elements.append(pdu)

    # 4. CRAHs (Perimeter & In-Row)
    crah_shape = create_box_representation(1200.0, 900.0, 2000.0)
    crah_positions = [(5000, 500), (12000, 500), (19000, 500), (24000, 500)]
    for i, (cx, cy) in enumerate(crah_positions):
        c_placement = create_placement(cx, cy, 0.0)
        crah = m.create_entity("IfcFlowTerminal",
            GlobalId=ifcopenshell.guid.new(),
            Name=f"CRAH-{i+1:02d}",
            ObjectType="CRAH",
            ObjectPlacement=c_placement,
            Representation=crah_shape
        )
        elements.append(crah)

    # 5. Overhead Services: Cable Tray, Busway, Chilled Water Pipe
    tray_shape = create_box_representation(683.0, 24000.0, 127.0)
    bus_shape = create_box_representation(128.0, 24000.0, 147.0)
    chw_shape = create_box_representation(168.3, 24000.0, 168.3)

    services = [
        ("CableTray", tray_shape, 2400.0, "IfcCableCarrierSegment"),
        ("Busway", bus_shape, 2450.0, "IfcElectricDistributionBoard"),
        ("CHWPipe", chw_shape, 2350.0, "IfcPipeSegment")
    ]
    for s_name, s_rep, s_z, s_class in services:
        s_placement = create_placement(10000.0, 0.0, s_z)
        serv_elem = m.create_entity(s_class,
            GlobalId=ifcopenshell.guid.new(),
            Name=s_name,
            ObjectType=s_name,
            ObjectPlacement=s_placement,
            Representation=s_rep
        )
        elements.append(serv_elem)

    # 6. Support / Hanger elements (at 1500 mm spacing intervals)
    support_shape = create_box_representation(100.0, 100.0, 600.0)
    for sx in range(2000, 26000, 1500):
        sup_placement = create_placement(float(sx), 12000.0, 2500.0)
        sup = m.create_entity("IfcBuildingElementProxy",
            GlobalId=ifcopenshell.guid.new(),
            Name=f"Support-{sx}",
            ObjectType="Hanger/Support",
            ObjectPlacement=sup_placement,
            Representation=support_shape
        )
        elements.append(sup)

    # 7. Service Drops / Terminations
    drop_shape = create_box_representation(50.0, 50.0, 400.0)
    for dx in range(3500, 25000, 3000):
        drop_placement = create_placement(float(dx), 4000.0, 2000.0)
        drop = m.create_entity("IfcFlowSegment",
            GlobalId=ifcopenshell.guid.new(),
            Name=f"Drop-{dx}",
            ObjectType="Drop/Termination",
            ObjectPlacement=drop_placement,
            Representation=drop_shape
        )
        elements.append(drop)

    # Containment
    m.create_entity("IfcRelContainedInSpatialStructure",
        GlobalId=ifcopenshell.guid.new(),
        RelatingStructure=storey,
        RelatedElements=elements
    )
    
    os.makedirs(os.path.dirname(filename), exist_ok=True)
    m.write(filename)
    print(f"Successfully generated model at {filename} with {len(elements)} elements.")

if __name__ == "__main__":
    out_path = sys.argv[1] if len(sys.argv) > 1 else "output/model.ifc"
    create_model(out_path)
