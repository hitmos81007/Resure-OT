import { useMemo } from "react";
import {
  Background,
  Controls,
  Edge,
  Node,
  ReactFlow,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { BusResult, LineResult } from "./api";

export function NetworkTopology({
  buses,
  lines,
}: {
  buses: BusResult[];
  lines: LineResult[];
}) {
  const { nodes, edges } = useMemo(() => {
    const flowNodes: Node[] = buses.map((bus, idx) => {
      const col = idx % 5;
      const row = Math.floor(idx / 5);
      const lowV = bus.vm_pu < 0.95;
      const highV = bus.vm_pu > 1.05;
      const borderColor = lowV || highV ? "#E8B35A" : "#54D9BB";
      return {
        id: String(bus.bus_id),
        position: { x: col * 170 + 20, y: row * 95 + 20 },
        data: {
          label: `Bus ${bus.bus_id} (${bus.vm_pu} pu)`,
        },
        style: {
          background: "#0B111B",
          color: "#E2E8F0",
          border: `1px solid ${borderColor}`,
          borderRadius: "6px",
          fontSize: "11px",
          fontFamily: "monospace",
          padding: "6px 8px",
          width: 145,
        },
      };
    });

    const flowEdges: Edge[] = lines.map((line) => ({
      id: `line-${line.line_id}`,
      source: String(line.from_bus),
      target: String(line.to_bus),
      label: `${line.loading_percent}%`,
      style: {
        stroke: line.loading_percent > 80 ? "#FF7777" : "#263547",
        strokeWidth: 2,
      },
      labelStyle: {
        fill: "#94A3B8",
        fontSize: 10,
      },
    }));

    return { nodes: flowNodes, edges: flowEdges };
  }, [buses, lines]);

  return (
    <div className="h-64 w-full rounded border border-[#263547] bg-[#0B111B]">
      <ReactFlow nodes={nodes} edges={edges} fitView proOptions={{ hideAttribution: true }}>
        <Background color="#263547" gap={16} />
        <Controls />
      </ReactFlow>
    </div>
  );
}
