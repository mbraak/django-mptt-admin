import type { Node } from "tree-element";

import { fireEvent, screen, waitFor, within } from "@testing-library/dom";
import userEvent, { type UserEvent } from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import {
    afterAll,
    afterEach,
    beforeAll,
    beforeEach,
    describe,
    expect,
    test,
    vi,
} from "vitest";

import initTree, { InitTreeOptions } from "./initTree";

const defaultTreeData = [
    {
        children: [
            {
                id: 2,
                name: "Africa",
                url: "/edit/2",
            },
        ],
        id: 1,
        name: "root",
        url: "/edit/1",
    },
];
let treeData = {};
let csrfTokenInRequest: null | string = null;
let user: UserEvent;

const server = setupServer();

beforeAll(() => {
    server.listen();
});

beforeEach(() => {
    treeData = defaultTreeData;
    csrfTokenInRequest = null;

    server.use(
        http.get("/tree", () => HttpResponse.json(treeData)),
        http.get("/no_data", () => new HttpResponse(null, { status: 404 })),
        http.post("/move", ({ request }) => {
            csrfTokenInRequest = request.headers.get("X-CSRFToken");
            return HttpResponse.json({});
        }),
    );

    document.body.replaceChildren();
    localStorage.clear();
    user = userEvent.setup();
});

afterEach(() => {
    server.resetHandlers();
});

afterAll(() => {
    server.close();
});

const createTreeElement = (dataUrl = "/tree") => {
    const treeElement = document.createElement("div");
    treeElement.dataset.url = dataUrl;
    treeElement.dataset.insert_at_url = "/add";
    document.body.append(treeElement);

    return treeElement;
};

const initTestTree = (
    treeElement: HTMLElement,
    paramOptions?: Partial<InitTreeOptions>,
) => {
    const defaultOptions: InitTreeOptions = {
        autoEscape: false,
        autoOpen: true,
        csrfCookieName: "csrf",
        dragAndDrop: false,
        hasAddPermission: true,
        hasChangePermission: true,
        insertAtUrl: "/add",
        rtl: false,
    };

    const options = { ...defaultOptions, ...paramOptions };

    initTree(treeElement, options);
};

const dispatchTreeEvent = (
    treeElement: HTMLElement,
    name: string,
    detail: Record<string, unknown>,
) => {
    treeElement.dispatchEvent(
        new CustomEvent(name, { bubbles: true, cancelable: true, detail }),
    );
};

const getNodeElement = (name: string): HTMLElement => {
    const nodeElement = screen.getByRole("treeitem", { name }).closest("li");

    if (!nodeElement) {
        throw new Error(`Node element not found for '${name}'`);
    }

    return nodeElement;
};

const getNodeTitle = (name: string): HTMLElement => {
    const titleElement = getNodeElement(name).querySelector<HTMLElement>(
        ":scope > .jqtree-element > .jqtree-title",
    );

    if (!titleElement) {
        throw new Error(`Title element not found for '${name}'`);
    }

    return titleElement;
};

test("initializes the tree", async () => {
    initTestTree(createTreeElement());

    expect(await screen.findByRole("tree")).toBeInTheDocument();
    expect(
        screen.getByRole("treeitem", { name: "Africa" }),
    ).toBeInTheDocument();
});

test("displays a message when the data cannot be loaded", async () => {
    const treeElement = createTreeElement("/no_data");
    initTestTree(treeElement);

    const spinner = screen.getByRole("status", { name: "Loading" });

    expect(spinner).toHaveClass("jqtree-spin");
    expect(spinner.parentElement).toBe(treeElement);

    expect(
        await screen.findByText("Error while loading the data from the server"),
    ).toBeInTheDocument();

    // the message replaces the spinner
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
});

test("displays a spinner while the data is loading", async () => {
    const treeElement = createTreeElement();
    initTestTree(treeElement);

    const spinner = screen.getByRole("status", { name: "Loading" });

    expect(spinner).toHaveClass("jqtree-spin");
    expect(spinner.parentElement).toBe(treeElement);

    expect(await screen.findByRole("tree")).toBeInTheDocument();
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
});

test("displays a spinner while the data of a node is loading", async () => {
    treeData = [
        {
            id: 1,
            load_on_demand: true,
            name: "root",
            url: "/edit/1",
        },
    ];

    // the request for the children of the root node is delayed, so that the
    // test can check the spinner while the node is loading
    let sendChildren = () => {
        // do nothing
    };
    const childrenRequested = new Promise<void>((resolve) => {
        sendChildren = resolve;
    });

    server.use(
        http.get("/tree", async ({ request }) => {
            const nodeId = new URL(request.url).searchParams.get("node");

            if (nodeId !== "1") {
                return HttpResponse.json(treeData);
            }

            await childrenRequested;
            return HttpResponse.json([
                { id: 2, name: "Africa", url: "/edit/2" },
            ]);
        }),
    );

    // autoOpen opens the root node, which loads its children from the server
    initTestTree(createTreeElement(), { autoOpen: true });

    // the spinner is displayed next to the title of the node
    await waitFor(() => {
        expect(
            within(getNodeElement("root")).getByRole("status", {
                name: "Loading",
            }),
        ).toBeInTheDocument();
    });

    const spinner = within(getNodeElement("root")).getByRole("status");

    expect(spinner.parentElement).toHaveClass("jqtree-element");
    expect(spinner.parentElement?.parentElement).toBe(getNodeElement("root"));

    sendChildren();

    expect(
        await screen.findByRole("treeitem", { name: "Africa" }),
    ).toBeInTheDocument();
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
});

test("labels the tree", async () => {
    initTestTree(createTreeElement(), { label: "Countries" });

    expect(
        await screen.findByRole("tree", { name: "Countries" }),
    ).toBeInTheDocument();
});

test("doesn't label the tree when there is no label", async () => {
    initTestTree(createTreeElement());

    expect(await screen.findByRole("tree")).not.toHaveAttribute("aria-label");
});

test("adds edit links when hasChangePermission is true", async () => {
    initTestTree(createTreeElement());

    expect(await screen.findByRole("tree")).toBeInTheDocument();

    const editLinks = screen.getAllByRole<HTMLAnchorElement>("link", {
        name: /^Edit /,
    });

    expect(editLinks).toHaveLength(2);
    expect(editLinks[0]?.href).toBe("http://localhost:3000/edit/1");
    expect(editLinks[0]?.textContent).toBe("(edit)");

    expect(screen.queryAllByRole("link", { name: /^View / })).toHaveLength(0);
});

test("adds view links when hasChangePermission is false", async () => {
    initTestTree(createTreeElement(), { hasChangePermission: false });

    expect(await screen.findByRole("tree")).toBeInTheDocument();

    const editLinks = screen.getAllByRole<HTMLAnchorElement>("link", {
        name: /^View /,
    });

    expect(editLinks).toHaveLength(2);
    expect(editLinks[0]?.href).toBe("http://localhost:3000/edit/1");
    expect(editLinks[0]?.textContent).toBe("(view)");

    expect(screen.queryAllByRole("link", { name: /^Edit / })).toHaveLength(0);
});

test("adds add links when hasAddPermission is true", async () => {
    initTestTree(createTreeElement());

    expect(await screen.findByRole("tree")).toBeInTheDocument();

    const addLinks = screen.getAllByRole<HTMLAnchorElement>("link", {
        name: /^Add child to /,
    });

    expect(addLinks).toHaveLength(2);
    expect(addLinks[0]?.href).toBe("http://localhost:3000/add?insert_at=1");
    expect(addLinks[0]?.textContent).toBe("(add)");
});

test("labels the edit and add links with the node name", async () => {
    initTestTree(createTreeElement());

    expect(await screen.findByRole("tree")).toBeInTheDocument();

    expect(
        screen.getByRole<HTMLAnchorElement>("link", { name: "Edit Africa" })
            .href,
    ).toBe("http://localhost:3000/edit/2");
    expect(
        screen.getByRole<HTMLAnchorElement>("link", {
            name: "Add child to Africa",
        }).href,
    ).toBe("http://localhost:3000/add?insert_at=2");
});

test("labels the view links with the node name", async () => {
    initTestTree(createTreeElement(), { hasChangePermission: false });

    expect(await screen.findByRole("tree")).toBeInTheDocument();

    expect(
        screen.getByRole("link", { name: "View Africa" }),
    ).toBeInTheDocument();
});

test("doesn't add add links when hasAddPermission is false", async () => {
    initTestTree(createTreeElement(), { hasAddPermission: false });

    expect(await screen.findByRole("tree")).toBeInTheDocument();

    const addLinks = screen.queryAllByRole("link", {
        name: /^Add child to /,
    });

    expect(addLinks).toHaveLength(0);
});

test("doesn't add links without node ids", async () => {
    treeData = [
        {
            children: [
                {
                    name: "Africa",
                    url: "/edit/2",
                },
            ],
            name: "root",
            url: "/edit/1",
        },
    ];

    initTestTree(createTreeElement());

    expect(await screen.findByRole("tree")).toBeInTheDocument();
    expect(
        screen.getByRole("treeitem", { name: "Africa" }),
    ).toBeInTheDocument();
    expect(screen.queryAllByRole("link")).toHaveLength(0);
});

test("renders a link for a closed node with rtl is false", async () => {
    initTestTree(createTreeElement(), { autoOpen: false });

    expect(await screen.findByRole("tree")).toBeInTheDocument();
    expect(screen.getByText("►")).toBeInTheDocument();
});

test("renders a link for a closed node with rtl is true", async () => {
    initTestTree(createTreeElement(), { autoOpen: false, rtl: true });

    expect(await screen.findByRole("tree")).toBeInTheDocument();
    expect(screen.getByText("◀")).toBeInTheDocument();
});

test("renders the button on the left when rtl is true", async () => {
    initTestTree(createTreeElement(), { autoOpen: false, rtl: true });

    expect(await screen.findByRole("tree")).toBeInTheDocument();

    // the button is placed before the title of the node
    const button = screen.getByText("◀");

    expect(button).toHaveClass("jqtree-toggler-left");
    expect(button.parentElement?.firstElementChild).toBe(button);
});

describe("animationSpeed", () => {
    const stubReducedMotion = (matches: boolean) => {
        vi.stubGlobal("matchMedia", (query: string) => ({
            matches: query === "(prefers-reduced-motion: reduce)" && matches,
        }));
    };

    const openNodeAndGetDuration = async () => {
        const animate = vi.spyOn(Element.prototype, "animate");

        expect(await screen.findByRole("tree")).toBeInTheDocument();

        await user.click(screen.getByText("►"));

        await waitFor(() => {
            expect(animate).toHaveBeenCalled();
        });

        const options = animate.mock.calls[0]?.[1] as KeyframeAnimationOptions;

        return options.duration;
    };

    afterEach(() => {
        vi.restoreAllMocks();
        vi.unstubAllGlobals();
    });

    test("uses the animation speed when reduced motion is not preferred", async () => {
        stubReducedMotion(false);
        initTestTree(createTreeElement(), {
            animationSpeed: 300,
            autoOpen: false,
        });

        expect(await openNodeAndGetDuration()).toBe(300);
    });

    test("disables the animation when reduced motion is preferred", async () => {
        stubReducedMotion(true);
        initTestTree(createTreeElement(), {
            animationSpeed: 300,
            autoOpen: false,
        });

        expect(await openNodeAndGetDuration()).toBe(0);
    });
});

test("renders the button on the right when rtl is false", async () => {
    initTestTree(createTreeElement(), { autoOpen: false, rtl: false });

    expect(await screen.findByRole("tree")).toBeInTheDocument();

    // the button is placed after the title of the node
    const button = screen.getByText("►");

    expect(button).toHaveClass("jqtree-toggler-right");
    expect(button.parentElement?.lastElementChild).toBe(button);
});

describe("autoOpen", () => {
    test("opens the nodes when autoOpen is true", async () => {
        initTestTree(createTreeElement(), { autoOpen: true });

        expect(await screen.findByRole("tree")).toBeInTheDocument();
        expect(screen.getByRole("treeitem", { name: "root" })).toHaveAttribute(
            "aria-expanded",
            "true",
        );
    });

    test("opens the nodes up to the level of autoOpen", async () => {
        initTestTree(createTreeElement(), { autoOpen: 0 });

        expect(await screen.findByRole("tree")).toBeInTheDocument();
        expect(screen.getByRole("treeitem", { name: "root" })).toHaveAttribute(
            "aria-expanded",
            "true",
        );
    });

    test("keeps the nodes closed when autoOpen is false", async () => {
        initTestTree(createTreeElement(), { autoOpen: false });

        expect(await screen.findByRole("tree")).toBeInTheDocument();
        expect(screen.getByRole("treeitem", { name: "root" })).toHaveAttribute(
            "aria-expanded",
            "false",
        );
    });
});

describe("autoEscape", () => {
    beforeEach(() => {
        treeData = [
            {
                children: [],
                id: 1,
                name: "<b>root</b>",
                url: "/edit/1",
            },
        ];
    });

    test("escapes the node name when autoEscape is true", async () => {
        initTestTree(createTreeElement(), { autoEscape: true });

        expect(await screen.findByRole("tree")).toBeInTheDocument();

        const title = screen.getByRole("treeitem", { name: "<b>root</b>" });

        expect(title).toHaveTextContent("<b>root</b>");
        expect(title.querySelector("b")).toBeNull();
    });

    test("renders the node name as html when autoEscape is false", async () => {
        initTestTree(createTreeElement(), { autoEscape: false });

        expect(await screen.findByRole("tree")).toBeInTheDocument();

        const title = screen.getByRole("treeitem", { name: "root" });

        expect(title).toHaveTextContent("root");
        expect(title.querySelector("b")).toBeInTheDocument();
        expect(
            screen.getByRole("link", { name: "Edit root" }),
        ).toBeInTheDocument();
    });
});

describe("dragAndDrop", () => {
    test("enables drag and drop", async () => {
        initTestTree(createTreeElement(), {
            dragAndDrop: true,
            hasChangePermission: true,
        });

        expect(await screen.findByRole("tree")).toHaveClass("jqtree-dnd");
    });

    test("doesn't enable drag and drop when dragAndDrop is false", async () => {
        initTestTree(createTreeElement(), {
            dragAndDrop: false,
            hasChangePermission: true,
        });

        expect(await screen.findByRole("tree")).not.toHaveClass("jqtree-dnd");
    });

    test("doesn't enable drag and drop without change permission", async () => {
        initTestTree(createTreeElement(), {
            dragAndDrop: true,
            hasChangePermission: false,
        });

        expect(await screen.findByRole("tree")).not.toHaveClass("jqtree-dnd");
    });
});

describe("saveState", () => {
    test("saves the state of the tree", async () => {
        initTestTree(createTreeElement(), {
            autoOpen: false,
            saveState: "myapp_mymodel",
        });

        expect(await screen.findByRole("tree")).toBeInTheDocument();

        // open the root node
        await user.click(screen.getByText("►"));

        await waitFor(() => {
            expect(localStorage.getItem("myapp_mymodel")).toStrictEqual(
                JSON.stringify({ open_nodes: [1], selected_node: [] }),
            );
        });
    });

    test("doesn't save the state when saveState is undefined", async () => {
        initTestTree(createTreeElement(), {
            autoOpen: false,
            saveState: undefined,
        });

        expect(await screen.findByRole("tree")).toBeInTheDocument();

        await user.click(screen.getByText("►"));

        expect(localStorage).toHaveLength(0);
    });
});

describe("useContextMenu", () => {
    const rightClickNode = async (name: string) => {
        await user.pointer({
            keys: "[MouseRight]",
            target: getNodeTitle(name),
        });
    };

    test("triggers a contextmenu event when useContextMenu is true", async () => {
        const treeElement = createTreeElement();
        const handleContextMenu = vi.fn();
        treeElement.addEventListener("tree.contextmenu", handleContextMenu);

        initTestTree(treeElement, { autoOpen: true, useContextMenu: true });

        expect(await screen.findByRole("tree")).toBeInTheDocument();

        await rightClickNode("Africa");

        expect(handleContextMenu).toHaveBeenCalledOnce();

        const event = handleContextMenu.mock.calls[0]?.[0] as CustomEvent<{
            node: Node;
        }>;

        expect(event.detail.node.name).toBe("Africa");
    });

    test("doesn't trigger a contextmenu event when useContextMenu is undefined", async () => {
        const treeElement = createTreeElement();
        const handleContextMenu = vi.fn();
        treeElement.addEventListener("tree.contextmenu", handleContextMenu);

        initTestTree(treeElement, { autoOpen: true });

        expect(await screen.findByRole("tree")).toBeInTheDocument();

        await rightClickNode("Africa");

        expect(handleContextMenu).not.toHaveBeenCalled();
    });
});

describe("tree.move event", () => {
    const triggerTreeMove = (
        treeElement: HTMLElement,
        movedNodeOverrides?: { element?: HTMLElement; move_url?: string },
    ) => {
        const doMove = vi.fn();
        const movedNode = {
            element: getNodeElement("Africa"),
            id: 1,
            move_url: "/move",
            ...movedNodeOverrides,
        };
        const targetNode = {
            id: 2,
        };

        const moveInfo = {
            doMove,
            movedNode,
            originalEvent: {},
            position: "after",
            previousParent: null,
            targetNode,
        };

        dispatchTreeEvent(treeElement, "tree.move", { moveInfo });

        return doMove;
    };

    test("sends a move request to the server", async () => {
        const moveRequests: { body: string; url: string }[] = [];

        server.use(
            http.post("/move", async ({ request }) => {
                moveRequests.push({
                    body: await request.text(),
                    url: request.url,
                });
                return HttpResponse.json({});
            }),
        );

        const treeElement = createTreeElement();
        initTestTree(treeElement);

        expect(await screen.findByRole("tree")).toBeInTheDocument();

        triggerTreeMove(treeElement);

        await waitFor(() => {
            expect(moveRequests).toHaveLength(1);
        });

        expect(moveRequests[0]).toStrictEqual({
            body: "position=after&target_id=2",
            url: "http://localhost:3000/move",
        });
    });

    test("doesn't send a request when the moved node has no element", async () => {
        const requestPaths: string[] = [];

        server.use(
            http.post("*", ({ request }) => {
                requestPaths.push(new URL(request.url).pathname);
                return HttpResponse.json({});
            }),
        );

        const treeElement = createTreeElement();
        initTestTree(treeElement);

        expect(await screen.findByRole("tree")).toBeInTheDocument();

        // this move is ignored, because the node has no element
        triggerTreeMove(treeElement, {
            element: undefined,
            move_url: "/move_without_element",
        });

        // do a second move that is valid; when its request is handled, a
        // request for the first move would already have been recorded
        const doMove = triggerTreeMove(treeElement);

        await waitFor(() => {
            expect(doMove).toHaveBeenCalled();
        });

        expect(requestPaths).toStrictEqual(["/move"]);
    });

    test("doesn't let the tree move the node before the server responds", async () => {
        const treeElement = createTreeElement();
        initTestTree(treeElement);

        expect(await screen.findByRole("tree")).toBeInTheDocument();

        // This listener runs after the listener of initTree
        let moveEvent: Event | undefined;
        treeElement.addEventListener("tree.move", (e) => {
            moveEvent = e;
        });

        const doMove = triggerTreeMove(treeElement);

        // The tree only moves the node itself when the event isn't cancelled
        expect(moveEvent?.defaultPrevented).toBe(true);

        await waitFor(() => {
            expect(doMove).toHaveBeenCalled();
        });
    });

    test("displays a spinner while the move request is pending", async () => {
        // Delay the response, so the test can check the spinner
        let sendResponse = () => {
            // do nothing
        };
        const responseSent = new Promise<void>((resolve) => {
            sendResponse = resolve;
        });

        server.use(
            http.post("/move", async () => {
                await responseSent;
                return HttpResponse.json({});
            }),
        );

        const treeElement = createTreeElement();
        initTestTree(treeElement);

        expect(await screen.findByRole("tree")).toBeInTheDocument();

        const doMove = triggerTreeMove(treeElement);

        const spinner = screen.getByRole("status", { name: "Loading" });

        expect(spinner.parentElement).toBe(treeElement);

        sendResponse();

        await waitFor(() => {
            expect(doMove).toHaveBeenCalled();
        });

        expect(screen.queryByRole("status")).not.toBeInTheDocument();
    });

    test("calls doMove", async () => {
        const treeElement = createTreeElement();
        initTestTree(treeElement);

        expect(await screen.findByRole("tree")).toBeInTheDocument();

        const doMove = triggerTreeMove(treeElement);

        await waitFor(() => {
            expect(doMove).toHaveBeenCalled();
        });
    });

    test("sets the csrf cookie with a crsf cookie", async () => {
        document.cookie = "csrf=csrf1";

        const treeElement = createTreeElement();
        initTestTree(treeElement);

        expect(await screen.findByRole("tree")).toBeInTheDocument();

        const doMove = triggerTreeMove(treeElement);

        await waitFor(() => {
            expect(doMove).toHaveBeenCalled();
        });

        expect(csrfTokenInRequest).toBe("csrf1");
    });

    test("sets the csrf cookie with a crsf cookie and a csrfCookieName parameter", async () => {
        document.cookie = "csrf=; expires=Thu, 01 Jan 1970 00:00:00 GMT";
        document.cookie = "otherName=value1";

        const treeElement = createTreeElement();
        initTestTree(treeElement, { csrfCookieName: "otherName" });

        expect(await screen.findByRole("tree")).toBeInTheDocument();

        const doMove = triggerTreeMove(treeElement);

        await waitFor(() => {
            expect(doMove).toHaveBeenCalled();
        });

        expect(csrfTokenInRequest).toBe("value1");
    });

    test("sets the csrf cookie with a crsf cookie and an empty csrfCookieName parameter", async () => {
        document.cookie = "csrf=testcsrf";

        const treeElement = createTreeElement();
        initTestTree(treeElement, { csrfCookieName: undefined });

        expect(await screen.findByRole("tree")).toBeInTheDocument();

        const doMove = triggerTreeMove(treeElement);

        await waitFor(() => {
            expect(doMove).toHaveBeenCalled();
        });

        expect(csrfTokenInRequest).toBe("");
    });

    test.each([
        {
            cookie: "csrfX; csrf=csrf1",
            expected: "csrf1",
            title: "ignores a cookie without a name",
        },
        {
            cookie: "csrf=100%",
            expected: "100%",
            title: "uses the raw value of a csrf cookie that can't be decoded",
        },
        {
            cookie: "csrf=a%20b=c",
            expected: "a b=c",
            title: "decodes the csrf cookie",
        },
    ])("$title", async ({ cookie, expected }) => {
        const cookieSpy = vi
            .spyOn(document, "cookie", "get")
            .mockReturnValue(cookie);

        try {
            const treeElement = createTreeElement();
            initTestTree(treeElement);

            expect(await screen.findByRole("tree")).toBeInTheDocument();

            const doMove = triggerTreeMove(treeElement);

            await waitFor(() => {
                expect(doMove).toHaveBeenCalled();
            });

            expect(csrfTokenInRequest).toBe(expected);
        } finally {
            cookieSpy.mockRestore();
        }
    });

    test("displays an error message when the move fails", async () => {
        server.use(
            http.post("/move", () => new HttpResponse(null, { status: 500 })),
        );

        const treeElement = createTreeElement();
        initTestTree(treeElement);

        expect(await screen.findByRole("tree")).toBeInTheDocument();

        const doMove = triggerTreeMove(treeElement);

        const africaElement = getNodeElement("Africa");

        expect(
            await within(africaElement).findByText("move failed"),
        ).toBeInTheDocument();
        expect(doMove).not.toHaveBeenCalled();
    });

    test("removes the error message when the node is moved again", async () => {
        server.use(
            http.post("/move", () => new HttpResponse(null, { status: 500 })),
        );

        const treeElement = createTreeElement();
        initTestTree(treeElement);

        expect(await screen.findByRole("tree")).toBeInTheDocument();

        triggerTreeMove(treeElement);

        expect(await screen.findByText("move failed")).toBeInTheDocument();

        server.use(http.post("/move", () => HttpResponse.json({})));

        const doMove = triggerTreeMove(treeElement);

        expect(screen.queryByText("move failed")).not.toBeInTheDocument();

        await waitFor(() => {
            expect(doMove).toHaveBeenCalled();
        });
    });

    test("sets the csrf cookie with a hidden csrf input", async () => {
        document.cookie = "csrf=; expires=Thu, 01 Jan 1970 00:00:00 GMT";

        const csrfInput = document.createElement("input");
        csrfInput.setAttribute("name", "csrfmiddlewaretoken");
        csrfInput.setAttribute("value", "csrf_test");
        csrfInput.setAttribute("type", "hidden");
        document.body.append(csrfInput);

        const treeElement = createTreeElement();
        initTestTree(treeElement);

        expect(await screen.findByRole("tree")).toBeInTheDocument();

        const doMove = triggerTreeMove(treeElement);

        await waitFor(() => {
            expect(doMove).toHaveBeenCalled();
        });

        expect(csrfTokenInRequest).toBe("csrf_test");
    });

    test("sets the csrf cookie with a hidden csrf input when csrfCookieName is empty", async () => {
        // With CSRF_USE_SESSIONS, the CSRF cookie name is empty and there may be no
        // cookies at all, because the session cookie is HttpOnly
        for (const cookie of document.cookie.split("; ")) {
            const name = cookie.split("=")[0] ?? "";
            document.cookie = `${name}=; expires=Thu, 01 Jan 1970 00:00:00 GMT`;
        }

        const csrfInput = document.createElement("input");
        csrfInput.setAttribute("name", "csrfmiddlewaretoken");
        csrfInput.setAttribute("value", "csrf_test");
        csrfInput.setAttribute("type", "hidden");
        document.body.append(csrfInput);

        const treeElement = createTreeElement();
        initTestTree(treeElement, { csrfCookieName: "" });

        expect(await screen.findByRole("tree")).toBeInTheDocument();

        const doMove = triggerTreeMove(treeElement);

        await waitFor(() => {
            expect(doMove).toHaveBeenCalled();
        });

        expect(document.cookie).toBe("");
        expect(csrfTokenInRequest).toBe("csrf_test");
    });
});

describe("selecting a node", () => {
    const getNodeLinks = (nodeElement: HTMLElement) => {
        const elementDiv = nodeElement.querySelector<HTMLElement>(
            ":scope > .jqtree-element",
        );

        if (!elementDiv) {
            throw new Error("Element div not found");
        }

        return {
            addLink: within(elementDiv).getByRole("link", { name: /^Add child to / }),
            editLink: within(elementDiv).getByRole("link", { name: /^Edit / }),
        };
    };

    const clickNode = async (name: string) => {
        await user.click(getNodeTitle(name));
    };

    test("sets the tabindex of the edit links when a node is selected", async () => {
        const treeElement = createTreeElement();
        initTestTree(treeElement);

        expect(await screen.findByRole("tree")).toBeInTheDocument();

        const africaElement = getNodeElement("Africa");
        const { addLink, editLink } = getNodeLinks(africaElement);

        expect(editLink).toHaveAttribute("tabindex", "-1");
        expect(addLink).toHaveAttribute("tabindex", "-1");

        await clickNode("Africa");

        expect(editLink).toHaveAttribute("tabindex", "0");
        expect(addLink).toHaveAttribute("tabindex", "0");
    });

    test("resets the tabindex of the edit links when a node is deselected", async () => {
        const treeElement = createTreeElement();
        initTestTree(treeElement);

        expect(await screen.findByRole("tree")).toBeInTheDocument();

        const { addLink, editLink } = getNodeLinks(getNodeElement("Africa"));

        await clickNode("Africa");

        expect(editLink).toHaveAttribute("tabindex", "0");
        expect(addLink).toHaveAttribute("tabindex", "0");

        // clicking the selected node deselects it
        await clickNode("Africa");

        expect(editLink).toHaveAttribute("tabindex", "-1");
        expect(addLink).toHaveAttribute("tabindex", "-1");
    });

    test("doesn't change the tabindex of the edit links of child nodes", async () => {
        const treeElement = createTreeElement();
        initTestTree(treeElement);

        expect(await screen.findByRole("tree")).toBeInTheDocument();

        const rootLinks = getNodeLinks(getNodeElement("root"));
        const africaLinks = getNodeLinks(getNodeElement("Africa"));

        await clickNode("root");

        expect(rootLinks.editLink).toHaveAttribute("tabindex", "0");
        expect(rootLinks.addLink).toHaveAttribute("tabindex", "0");
        expect(africaLinks.editLink).toHaveAttribute("tabindex", "-1");
        expect(africaLinks.addLink).toHaveAttribute("tabindex", "-1");

        await clickNode("Africa");

        expect(rootLinks.editLink).toHaveAttribute("tabindex", "-1");
        expect(rootLinks.addLink).toHaveAttribute("tabindex", "-1");
        expect(africaLinks.editLink).toHaveAttribute("tabindex", "0");
        expect(africaLinks.addLink).toHaveAttribute("tabindex", "0");
    });
});

describe("edge cases", () => {
    test("displays an error message when the move request fails", async () => {
        server.use(http.post("/move", () => HttpResponse.error()));

        const treeElement = createTreeElement();
        initTestTree(treeElement);

        expect(await screen.findByRole("tree")).toBeInTheDocument();

        const doMove = vi.fn();
        dispatchTreeEvent(treeElement, "tree.move", {
            moveInfo: {
                doMove,
                movedNode: {
                    element: getNodeElement("Africa"),
                    id: 2,
                    move_url: "/move",
                },
                position: "after",
                targetNode: { id: 1 },
            },
        });

        expect(
            await within(getNodeElement("Africa")).findByText("move failed"),
        ).toBeInTheDocument();
        expect(doMove).not.toHaveBeenCalled();
        expect(screen.queryByRole("status")).not.toBeInTheDocument();
    });

    test("doesn't add add links without an insertAtUrl", async () => {
        initTestTree(createTreeElement(), { insertAtUrl: undefined });

        expect(await screen.findByRole("tree")).toBeInTheDocument();
        expect(
            screen.getAllByRole("link", { name: /^Edit / }),
        ).toHaveLength(2);
        expect(
            screen.queryAllByRole("link", { name: /^Add child to / }),
        ).toHaveLength(0);
    });

    test("renders focusable links for a node that is selected when it's rendered", async () => {
        // The saved state selects Africa, so it's selected when it's rendered
        localStorage.setItem(
            "myapp_mymodel",
            JSON.stringify({ open_nodes: [1], selected_node: [2] }),
        );

        initTestTree(createTreeElement(), {
            autoOpen: false,
            saveState: "myapp_mymodel",
        });

        expect(await screen.findByRole("tree")).toBeInTheDocument();

        const africaElement = getNodeElement("Africa");

        expect(
            within(africaElement).getByRole("link", { name: "Edit Africa" }),
        ).toHaveAttribute("tabindex", "0");
        expect(
            within(africaElement).getByRole("link", { name: "Add child to Africa" }),
        ).toHaveAttribute("tabindex", "0");
    });

    test("ignores loading events for a node without an element or id", async () => {
        const treeElement = createTreeElement();
        initTestTree(treeElement);

        expect(await screen.findByRole("tree")).toBeInTheDocument();

        // A node without an element: there is no place for the spinner
        dispatchTreeEvent(treeElement, "tree.loading_data", { node: { id: 5 } });
        dispatchTreeEvent(treeElement, "tree.loaded_data", { node: { id: 5 } });

        // A node without an ID: the spinner can't be found again
        const africaElement = getNodeElement("Africa");
        dispatchTreeEvent(treeElement, "tree.loading_data", {
            node: { element: africaElement },
        });
        dispatchTreeEvent(treeElement, "tree.loaded_data", {
            node: { element: africaElement },
        });

        expect(screen.queryByRole("status")).not.toBeInTheDocument();
    });
});

describe("mouseDelay", () => {
    const pressMouseOnNode = async (options?: Partial<InitTreeOptions>) => {
        initTestTree(createTreeElement(), { dragAndDrop: true, ...options });

        expect(await screen.findByRole("tree")).toBeInTheDocument();

        const setTimeoutSpy = vi.spyOn(window, "setTimeout");
        fireEvent.mouseDown(getNodeTitle("Africa"), { button: 0 });

        const delays = setTimeoutSpy.mock.calls.map(([, delay]) => delay);
        setTimeoutSpy.mockRestore();

        return delays;
    };

    test("passes the mouse delay to the tree", async () => {
        expect(await pressMouseOnNode({ mouseDelay: 500 })).toContain(500);
    });

    test("starts dragging without a delay when the mouse delay is 0", async () => {
        expect(await pressMouseOnNode({ mouseDelay: 0 })).toHaveLength(0);
    });

    test("uses the default delay of the tree without a mouse delay", async () => {
        expect(await pressMouseOnNode()).toContain(300);
    });
});
